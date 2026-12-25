"""Tests for GET /api/summary — the first router converted to a typed
response model (issue #96). They pin the response shape the frontend's
hand-maintained types.ts expects, including the None -> 0 coercion on the
SUM totals (a user with no games gets zeros, not nulls) and ISO datetime
serialization of last_sync.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app import auth
from app.db.repositories.accounts import upsert_account
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.summary import Summary
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username="parent") -> int:
    user = await create_user(db_conn, username, auth.hash_password("parentpassword1"), is_admin=True)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": username, "password": "parentpassword1"})
    return user["id"]


async def test_summary_empty_user_gets_zeroed_totals(db_conn, client):
    await _login(db_conn, client)
    resp = await client.get("/api/summary")
    assert resp.status_code == 200
    body = resp.json()
    # SUM() over no rows is NULL in Postgres; the contract says 0.
    assert body == {
        "total_games": 0,
        "total_earned": 0,
        "total_possible": 0,
        "overall_pct": 0,
        "perfect_games": 0,
        "by_platform": [],
    }
    Summary.model_validate(body)


async def test_summary_by_platform_shape(db_conn, client):
    user_id = await _login(db_conn, client)
    account_id = await upsert_account(db_conn, user_id, "steam", "steam-1", {}, "Steam User")
    game = await upsert_platform_game(db_conn, "steam", "app-1", "Game One", None, 10)
    await upsert_user_game(db_conn, account_id, game, 120, 4, 10)
    await db_conn.execute(
        "INSERT INTO sync_runs (platform, linked_account_id, finished_at, status) "
        "VALUES ('steam', %s, %s, 'ok')",
        (account_id, datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc)),
    )
    await db_conn.commit()

    resp = await client.get("/api/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_games"] == 1
    assert body["total_earned"] == 4
    assert body["total_possible"] == 10
    assert body["overall_pct"] == 40.0
    assert body["perfect_games"] == 0
    assert body["by_platform"] == [
        {
            "platform": "steam",
            "games": 1,
            "earned": 4,
            "possible": 10,
            "pct": 40.0,
            "total_playtime_minutes": 120,
            "last_sync": "2026-12-10T08:30:00Z",
            "most_played": True,
        }
    ]
    # The served body validates against the declared contract.
    Summary.model_validate(body)
