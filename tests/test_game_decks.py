"""
Tests for the deck payload of `GET /api/games` once several platform
entries point at the same canonical game: one row per deck, deck totals
independent of the active filters, and the merged cross-platform
achievement progress.
"""

import pytest

from app.db.achievements import upsert_achievement, upsert_user_achievement
from app.db.games import upsert_platform_game, upsert_user_game
from tests.conftest import requires_db
# `client` is a pytest fixture; importing it makes it available to this module.
from tests.test_game_groups import _group, _setup, client  # noqa: F401

pytestmark = requires_db


async def _library(client, **params) -> dict:
    r = await client.get("/api/games", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _grouped_deck(db_conn, client) -> dict:
    """The two-entry deck, with a cover only on the Steam entry."""
    g = await _setup(db_conn, client)
    await db_conn.execute(
        "UPDATE platform_games SET sgdb_cover_url = %s WHERE id = %s", ("https://cdn/steam.png", g["steam"])
    )
    await db_conn.commit()
    target = (await _group(client, g["steam"], g["gog"])).json()["canonical_game_id"]
    return {**g, "target": target}


async def test_grouped_entries_come_back_as_one_deck(db_conn, client):
    g = await _grouped_deck(db_conn, client)

    body = await _library(client)
    assert body["total"] == 1
    [row] = body["games"]
    # the best-progressed entry represents the deck
    assert row["platform_game_id"] == g["gog"]
    assert row["platform"] == "gog"
    assert row["canonical_game_id"] == g["target"]
    assert row["canonical_name"] == "Hades Deluxe Edition"
    assert row["deck"] == {
        "playtime_minutes": 15,
        "cover_url": "https://cdn/steam.png",
        "progress": None,  # no achievement rows were seeded
        "members": [
            {**row, "platform_game_id": g["gog"], "platform": "gog", "name": "Hades Deluxe Edition",
             "playtime_minutes": 5, "completion_pct": 80, "earned_achievements": 8, "deck": None},
            {**row, "platform_game_id": g["steam"], "platform": "steam", "name": "Hades",
             "platform_app_id": "100", "sgdb_cover_url": "https://cdn/steam.png",
             "playtime_minutes": 10, "completion_pct": 50, "earned_achievements": 5, "deck": None},
        ],
    }
    # no deck-building column leaks into the payload
    assert not {"gkey", "g_pct", "g_play", "rn", "raw_name"} & row.keys()


async def test_ungrouped_entries_carry_no_deck(db_conn, client):
    await _setup(db_conn, client)

    body = await _library(client)
    assert body["total"] == 2
    assert all(g["deck"] is None and g["canonical_game_id"] is None for g in body["games"])


async def test_decks_sort_by_their_total_playtime(db_conn, client):
    g = await _setup(db_conn, client)
    long_game = await upsert_platform_game(db_conn, "steam", "101", "Long Game", None, 10)
    await upsert_user_game(db_conn, g["steam_acc"], long_game, 12, 0, 10)
    await db_conn.commit()
    await _group(client, g["steam"], g["gog"])

    body = await _library(client, sort="playtime")
    assert [(x["name"], x["deck"]["playtime_minutes"] if x["deck"] else x["playtime_minutes"]) for x in body["games"]] == [
        ("Hades Deluxe Edition", 15), ("Long Game", 12),
    ]


async def test_a_deck_matches_a_search_on_any_member_and_keeps_all_members(db_conn, client):
    await _grouped_deck(db_conn, client)

    body = await _library(client, search="Hades")
    assert body["total"] == 1
    assert [m["name"] for m in body["games"][0]["deck"]["members"]] == ["Hades Deluxe Edition", "Hades"]


async def test_deck_completion_filters_look_at_every_member(db_conn, client):
    await _grouped_deck(db_conn, client)

    assert (await _library(client, completion="completed"))["total"] == 0
    assert (await _library(client, completion="in_progress"))["total"] == 1
    assert (await _library(client, completion="not_started"))["total"] == 0
    # a platform filter shows the deck when any member is on that platform
    assert (await _library(client, platform="gog"))["total"] == 1


async def test_deck_progress_merges_achievements_by_name(db_conn, client):
    g = await _setup(db_conn, client)
    dedication_s = await upsert_achievement(db_conn, g["steam"], "s1", "Dedication", "", None, None, None)
    await upsert_achievement(db_conn, g["steam"], "s2", "Only X", "", None, None, None)
    await upsert_achievement(db_conn, g["gog"], "g1", "dedication", "", None, None, None)
    await upsert_user_achievement(db_conn, g["steam_acc"], dedication_s, True, None)
    await db_conn.commit()
    await _group(client, g["steam"], g["gog"])

    [row] = (await _library(client))["games"]
    # "Dedication" is shared (earned on Steam), "Only X" is Steam's own and locked
    assert row["deck"]["progress"] == {"earned": 1, "total": 2, "pct": 50.0}



async def test_deck_row_reports_the_sum_of_member_remaining_time(db_conn, client):
    from app.db.games import update_hltb

    g = await _grouped_deck(db_conn, client)
    # completionist 100h on both entries; the seeded progress is gog 80%, steam 50%
    await update_hltb(db_conn, g["gog"], 10, None, 100)
    await update_hltb(db_conn, g["steam"], 20, None, 100)
    await db_conn.commit()

    [row] = (await _library(client, sort="fastest"))["games"]
    # deck card shows the total across members: 100*20% + 100*50%
    assert float(row["hltb_remaining"]) == 70.0
    # members keep their own per-entry estimates
    members = {m["platform"]: m for m in row["deck"]["members"]}
    assert float(members["gog"]["hltb_remaining"]) == 20.0
    assert float(members["steam"]["hltb_remaining"]) == 50.0


async def test_deck_remaining_is_null_unless_every_member_has_a_figure(db_conn, client):
    from app.db.games import update_hltb

    g = await _grouped_deck(db_conn, client)
    # only the gog entry has an HLTB figure: the deck total is unknown, not partial
    await update_hltb(db_conn, g["gog"], 10, None, 100)
    await db_conn.commit()

    [row] = (await _library(client))["games"]
    assert row["hltb_remaining"] is None
    members = {m["platform"]: m for m in row["deck"]["members"]}
    assert float(members["gog"]["hltb_remaining"]) == 20.0
    assert members["steam"]["hltb_remaining"] is None


async def test_hltb_figures_copy_to_deck_members_without_a_new_lookup(db_conn, client):
    from app.db import _fetchrow
    from app.db.games import copy_hltb_within_decks, update_hltb

    g = await _grouped_deck(db_conn, client)
    await update_hltb(db_conn, g["steam"], 10, 20, 100)
    await db_conn.commit()

    await copy_hltb_within_decks(db_conn)
    await db_conn.commit()

    row = await _fetchrow(
        db_conn, "SELECT hltb_main, hltb_extra, hltb_complete FROM platform_games WHERE id = %s", g["gog"]
    )
    assert (row["hltb_main"], row["hltb_extra"], row["hltb_complete"]) == (10, 20, 100)
