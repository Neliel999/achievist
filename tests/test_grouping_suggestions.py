"""
DB-backed tests for GET /api/games/grouping-suggestions and its dismiss
endpoint. The matching rules themselves are in test_grouping.py.
"""

import httpx
import pytest

from app import auth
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


async def _seed_catherine(db_conn, client) -> dict:
    """A logged-in user owning two listings of Catherine: Full Body."""
    user = await create_user(db_conn, "parent", auth.hash_password("parentpassword1"), is_admin=True)
    steam_acc = await upsert_account(db_conn, user["id"], "steam", "111", {})
    gog_acc = await upsert_account(db_conn, user["id"], "gog", "222", {})
    steam = await upsert_platform_game(db_conn, "steam", "100", "Catherine: Full Body", None, 10)
    gog = await upsert_platform_game(db_conn, "gog", "200", "Catherine Full Body", None, 10)
    await upsert_user_game(db_conn, steam_acc, steam, 10, 5, 10)
    await upsert_user_game(db_conn, gog_acc, gog, 5, 8, 10)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "parent", "password": "parentpassword1"})
    return {"steam": steam, "gog": gog}


async def test_grouping_suggestions_list_unconfirmed_matches(db_conn, client):
    g = await _seed_catherine(db_conn, client)

    r = await client.get("/api/games/grouping-suggestions")
    assert r.status_code == 200, r.text
    [suggestion] = r.json()["suggestions"]
    assert [x["platform_game_id"] for x in suggestion["games"]] == [g["steam"], g["gog"]]
    assert {x["platform"] for x in suggestion["games"]} == {"steam", "gog"}


async def test_dismissed_entries_are_not_suggested_again(db_conn, client):
    g = await _seed_catherine(db_conn, client)

    r = await client.post(
        "/api/games/grouping-suggestions/dismiss",
        params=[("ids", g["steam"]), ("ids", g["gog"])],
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"dismissed": 1}

    r = await client.get("/api/games/grouping-suggestions")
    assert r.json() == {"suggestions": []}


async def test_grouped_entries_are_not_suggested(db_conn, client):
    g = await _seed_catherine(db_conn, client)
    r = await client.post("/api/games/group", params=[("ids", g["steam"]), ("ids", g["gog"])])
    assert r.status_code == 200, r.text

    r = await client.get("/api/games/grouping-suggestions")
    assert r.json() == {"suggestions": []}


async def test_dismiss_rejects_a_game_outside_the_callers_library(db_conn, client):
    g = await _seed_catherine(db_conn, client)
    foreign = await upsert_platform_game(db_conn, "psn", "300", "Someone Elses Game", None, 5)
    await db_conn.commit()

    r = await client.post("/api/games/grouping-suggestions/dismiss", params={"ids": foreign})
    assert r.status_code == 404
    assert (await client.get("/api/games/grouping-suggestions")).json()["suggestions"]
