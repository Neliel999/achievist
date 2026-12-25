"""
Tests for the deck payload of `GET /api/games` once several platform
entries point at the same canonical game: one row per deck, deck totals
independent of the active filters, and the merged cross-platform
achievement progress.
"""

import pytest

from app.db.repositories.achievements import upsert_achievement, upsert_user_achievement
from app.db.repositories.games import upsert_platform_game, upsert_user_game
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


async def test_grouped_entries_come_back_as_one_deck_item(db_conn, client):
    g = await _grouped_deck(db_conn, client)

    body = await _library(client)
    assert body["total"] == 1
    [item] = body["games"]
    # a grouped entry is a deck item — not a game row carrying a deck (issue #176)
    assert item["type"] == "deck"
    assert item["canonical_game_id"] == g["target"]
    assert item["name"] == "Hades Deluxe Edition"  # canonical name wins
    assert item["playtime_minutes"] == 15  # summed over members
    assert item["completion_pct"] == 80  # best member's
    assert item["cover_url"] == "https://cdn/steam.png"
    assert item["progress"] is None  # no achievement rows were seeded
    members = item["members"]
    # every member is a plain game item — no deck back-reference, no helper columns
    assert [m["name"] for m in members] == ["Hades Deluxe Edition", "Hades"]
    assert all(m["type"] == "game" and "deck" not in m for m in members)
    assert not any({"gkey", "g_pct", "g_play", "rn", "raw_name"} & m.keys() for m in members)
    # the best-progressed member comes first and is NOT duplicated at the top level
    assert members[0]["platform_game_id"] == g["gog"]
    assert members[0]["platform"] == "gog"
    assert members[0]["completion_pct"] == 80
    assert members[0]["earned_achievements"] == 8
    assert members[1]["platform_game_id"] == g["steam"]
    assert members[1]["sgdb_cover_url"] == "https://cdn/steam.png"
    assert members[1]["completion_pct"] == 50
    # no deck-building column leaks into the payload
    assert not {"gkey", "g_pct", "g_play", "rn", "raw_name"} & item.keys()


async def test_ungrouped_entries_are_plain_game_items(db_conn, client):
    await _setup(db_conn, client)

    body = await _library(client)
    assert body["total"] == 2
    assert all(
        g["type"] == "game" and "deck" not in g and g["canonical_game_id"] is None
        for g in body["games"]
    )


async def test_decks_sort_by_their_total_playtime(db_conn, client):
    g = await _setup(db_conn, client)
    long_game = await upsert_platform_game(db_conn, "steam", "101", "Long Game", None, 10)
    await upsert_user_game(db_conn, g["steam_acc"], long_game, 12, 0, 10)
    await db_conn.commit()
    await _group(client, g["steam"], g["gog"])

    body = await _library(client, sort="playtime")
    # deck items and plain game items both expose the sorted field at the top level
    assert [(x["name"], x["playtime_minutes"]) for x in body["games"]] == [
        ("Hades Deluxe Edition", 15), ("Long Game", 12),
    ]


async def test_a_deck_matches_a_search_on_any_member_and_keeps_all_members(db_conn, client):
    await _grouped_deck(db_conn, client)

    body = await _library(client, search="Hades")
    assert body["total"] == 1
    assert body["games"][0]["type"] == "deck"
    assert [m["name"] for m in body["games"][0]["members"]] == ["Hades Deluxe Edition", "Hades"]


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

    [item] = (await _library(client))["games"]
    assert item["type"] == "deck"
    # "Dedication" is shared (earned on Steam), "Only X" is Steam's own and locked
    assert item["progress"] == {"earned": 1, "total": 2, "pct": 50.0}

