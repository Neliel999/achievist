"""
Tests for canonical-game grouping: POST /api/games/group and
/api/games/ungroup. The deck payload is covered in test_game_decks.py.
"""

import httpx
import pytest

from app import auth
from app.db import fetchrow
from app.db.repositories.accounts import upsert_account
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.db.repositories.users import create_user
from app.main import app
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _setup(db_conn, client) -> dict:
    """A logged-in user owning one Steam and one GOG copy of "Hades"."""
    user = await create_user(db_conn, "parent", auth.hash_password("parentpassword1"), is_admin=True)
    steam_acc = await upsert_account(db_conn, user["id"], "steam", "111", {})
    gog_acc = await upsert_account(db_conn, user["id"], "gog", "222", {})
    steam = await upsert_platform_game(db_conn, "steam", "100", "Hades", None, 10)
    gog = await upsert_platform_game(db_conn, "gog", "200", "Hades Deluxe Edition", None, 10)
    await upsert_user_game(db_conn, steam_acc, steam, 10, 5, 10)  # 50 %
    await upsert_user_game(db_conn, gog_acc, gog, 5, 8, 10)  # 80 %
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "parent", "password": "parentpassword1"})
    return {"steam": steam, "gog": gog, "steam_acc": steam_acc, "gog_acc": gog_acc, "user": user}


async def _group(client, *ids) -> httpx.Response:
    return await client.post("/api/games/group", params=[("ids", i) for i in ids])


async def _canonical_id(db_conn, platform_game_id: int):
    row = await fetchrow(
        db_conn, "SELECT canonical_game_id AS c FROM platform_games WHERE id = %s", platform_game_id
    )
    return row["c"]


async def test_group_links_both_entries_to_one_canonical_game(db_conn, client):
    g = await _setup(db_conn, client)

    r = await _group(client, g["steam"], g["gog"])
    assert r.status_code == 200, r.text
    target = r.json()["canonical_game_id"]
    assert await _canonical_id(db_conn, g["steam"]) == target
    assert await _canonical_id(db_conn, g["gog"]) == target
    # the canonical game is named after the best-progressed entry
    row = await fetchrow(db_conn, "SELECT name FROM games WHERE id = %s", target)
    assert row["name"] == "Hades Deluxe Edition"


async def test_group_ignores_duplicate_ids_and_needs_two_games(db_conn, client):
    g = await _setup(db_conn, client)
    r = await _group(client, g["steam"], g["steam"])
    assert r.status_code == 400
    assert await _canonical_id(db_conn, g["steam"]) is None


async def test_group_rejects_a_game_outside_the_callers_library(db_conn, client):
    g = await _setup(db_conn, client)
    foreign = await upsert_platform_game(db_conn, "psn", "300", "Someone Elses Game", None, 5)
    await db_conn.commit()

    r = await _group(client, g["steam"], foreign)
    assert r.status_code == 404
    assert await _canonical_id(db_conn, g["steam"]) is None


async def test_group_merges_into_an_existing_group(db_conn, client):
    g = await _setup(db_conn, client)
    other = await upsert_platform_game(db_conn, "psn", "300", "Hades", None, 10)
    await upsert_user_game(db_conn, g["steam_acc"], other, 0, 0, 10)
    await db_conn.commit()

    first = (await _group(client, g["steam"], g["gog"])).json()["canonical_game_id"]
    # grouping one member of the existing group with a new entry extends it
    r = await _group(client, g["gog"], other)
    assert r.status_code == 200, r.text
    assert r.json()["canonical_game_id"] == first
    assert await _canonical_id(db_conn, other) == first
    # exactly one canonical game exists afterwards
    assert (await fetchrow(db_conn, "SELECT COUNT(*) AS n FROM games"))["n"] == 1


async def test_merging_two_groups_keeps_one_and_deletes_the_emptied_one(db_conn, client):
    g = await _setup(db_conn, client)
    a = await upsert_platform_game(db_conn, "psn", "300", "Hades", None, 10)
    b = await upsert_platform_game(db_conn, "xbox", "400", "Hades", None, 10)
    await upsert_user_game(db_conn, g["steam_acc"], a, 0, 0, 10)
    await upsert_user_game(db_conn, g["steam_acc"], b, 0, 0, 10)
    await db_conn.commit()
    await _group(client, g["steam"], g["gog"])
    await _group(client, a, b)

    # b is not in the request, but its group is being absorbed
    r = await _group(client, g["gog"], a)
    assert r.status_code == 200, r.text
    kept = r.json()["canonical_game_id"]
    for pg in (g["steam"], g["gog"], a, b):
        assert await _canonical_id(db_conn, pg) == kept
    assert (await fetchrow(db_conn, "SELECT COUNT(*) AS n FROM games"))["n"] == 1


async def test_ungroup_detaches_and_dissolves_a_one_member_group(db_conn, client):
    g = await _setup(db_conn, client)
    await _group(client, g["steam"], g["gog"])

    r = await client.post("/api/games/ungroup", params={"ids": g["gog"]})
    assert r.status_code == 200, r.text
    assert r.json() == {"ungrouped": 1}
    assert await _canonical_id(db_conn, g["gog"]) is None
    # one entry on its own is no longer a group
    assert await _canonical_id(db_conn, g["steam"]) is None
    assert (await fetchrow(db_conn, "SELECT COUNT(*) AS n FROM games"))["n"] == 0


async def test_ungroup_rejects_a_game_outside_the_callers_library(db_conn, client):
    g = await _setup(db_conn, client)
    foreign = await upsert_platform_game(db_conn, "psn", "300", "Someone Elses Game", None, 5)
    await db_conn.commit()

    r = await client.post("/api/games/ungroup", params={"ids": foreign})
    assert r.status_code == 404
