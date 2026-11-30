"""
Tests for the deck payload of `GET /api/games` once several platform
entries point at the same canonical game: one row per deck, deck totals
independent of the active filters, the flat member list behind ?deck=,
and the merged cross-platform achievement progress.
"""

import pytest

from app import db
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
    long_game = await db.upsert_platform_game(db_conn, "steam", "101", "Long Game", None, 10)
    await db.upsert_user_game(db_conn, g["steam_acc"], long_game, 12, 0, 10)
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


async def test_deck_param_lists_the_members_flat(db_conn, client):
    g = await _grouped_deck(db_conn, client)

    body = await _library(client, deck=g["target"], sort="name", completion="completed")
    assert body["total"] == 2
    assert [x["platform_game_id"] for x in body["games"]] == [g["gog"], g["steam"]]
    assert all(x["deck"] is None and x["canonical_game_id"] == g["target"] for x in body["games"])


async def test_deck_progress_merges_achievements_by_name(db_conn, client):
    g = await _setup(db_conn, client)
    dedication_s = await db.upsert_achievement(db_conn, g["steam"], "s1", "Dedication", "", None, None, None)
    await db.upsert_achievement(db_conn, g["steam"], "s2", "Only X", "", None, None, None)
    await db.upsert_achievement(db_conn, g["gog"], "g1", "dedication", "", None, None, None)
    await db.upsert_user_achievement(db_conn, g["steam_acc"], dedication_s, True, None)
    await db_conn.commit()
    await _group(client, g["steam"], g["gog"])

    [row] = (await _library(client))["games"]
    # "Dedication" is shared (earned on Steam), "Only X" is Steam's own and locked
    assert row["deck"]["progress"] == {"earned": 1, "total": 2, "pct": 50.0}

