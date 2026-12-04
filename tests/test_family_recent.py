"""
/api/activity/family/recent — the DB-backed "recent unlocks" feed behind the
Home widget. Unlike /api/activity/family (an in-memory ring buffer capped at
300 events that dies with the process), this reads user_achievements, so a
`days` look-back window is exact and survives restarts.

Covers: the default 7-day window, a custom window, the limit cap, newest
first, the family privacy gate (opted-in members plus yourself, never
opted-out strangers), and identity annotation.
"""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import auth
from app.db import _fetchrow
from app.db.users import create_user
from app.main import app
from tests.conftest import requires_db

pytestmark = requires_db

# Base "now" for seeded unlocked_at values — must be the real clock, because
# the endpoint computes its window from datetime.now(timezone.utc).
NOW = datetime.now(timezone.utc)


@pytest.fixture
async def client(db_conn):
    await create_user(db_conn, "parent", auth.hash_password("parentpassword1"), is_admin=True)
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), display_name="Kiddo")
    await create_user(db_conn, "stranger", auth.hash_password("strangerpassword1"))
    # only the kid opts in to sharing
    await db_conn.execute("UPDATE users SET share_stats = TRUE WHERE username = 'kid'")
    await db_conn.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        await c.post("/api/auth/login", json={"username": "parent", "password": "parentpassword1"})
        yield c


async def _unlock(db_conn, username: str, ach_name: str, unlocked_at: datetime) -> None:
    """One unlocked achievement for username's steam account, at the given time."""
    uid = (await _fetchrow(db_conn, "SELECT id FROM users WHERE username = %s", username))["id"]
    await db_conn.execute(
        "INSERT INTO linked_accounts (platform, external_id, user_id) VALUES ('steam', %s, %s)"
        " ON CONFLICT DO NOTHING",
        (f"{username}-steam", uid),
    )
    la_id = (await _fetchrow(
        db_conn,
        "SELECT id FROM linked_accounts WHERE platform = 'steam' AND external_id = %s",
        f"{username}-steam",
    ))["id"]
    await db_conn.execute(
        "INSERT INTO platform_games (platform, platform_app_id, name) VALUES ('steam', %s, 'Some Game')"
        " ON CONFLICT DO NOTHING",
        (f"{username}-app",),
    )
    pg_id = (await _fetchrow(
        db_conn, "SELECT id FROM platform_games WHERE platform = 'steam' AND platform_app_id = %s",
        f"{username}-app",
    ))["id"]
    await db_conn.execute(
        "INSERT INTO achievements (platform_game_id, platform_ach_id, name, points, icon_url)"
        " VALUES (%s, %s, %s, 10, NULL) ON CONFLICT DO NOTHING",
        (pg_id, ach_name, ach_name),
    )
    a_id = (await _fetchrow(
        db_conn, "SELECT id FROM achievements WHERE platform_game_id = %s AND platform_ach_id = %s",
        pg_id, ach_name,
    ))["id"]
    await db_conn.execute(
        "INSERT INTO user_achievements (linked_account_id, achievement_id, unlocked, unlocked_at)"
        " VALUES (%s, %s, TRUE, %s) ON CONFLICT DO NOTHING",
        (la_id, a_id, unlocked_at),
    )
    await db_conn.commit()


async def test_default_window_is_seven_days_newest_first(db_conn, client):
    await _unlock(db_conn, "parent", "old-ach", NOW - timedelta(days=10))
    await _unlock(db_conn, "parent", "new-ach", NOW - timedelta(days=1))
    await _unlock(db_conn, "parent", "mid-ach", NOW - timedelta(days=3))

    resp = await client.get("/api/activity/family/recent")
    assert resp.status_code == 200
    names = [e["achievement_name"] for e in resp.json()["events"]]
    assert names == ["new-ach", "mid-ach"]  # 10-day-old one is outside the default 7d


async def test_custom_window_and_limit(db_conn, client):
    for i in range(1, 6):
        await _unlock(db_conn, "parent", f"ach-{i}", NOW - timedelta(days=i))

    resp = await client.get("/api/activity/family/recent", params={"days": 30, "limit": 2})
    names = [e["achievement_name"] for e in resp.json()["events"]]
    assert names == ["ach-1", "ach-2"]

    # window actually widens: the 10-day-old unlock comes back with days=30
    await _unlock(db_conn, "parent", "old-ach", NOW - timedelta(days=10))
    resp = await client.get("/api/activity/family/recent", params={"days": 30})
    names = [e["achievement_name"] for e in resp.json()["events"]]
    assert "old-ach" in names
    # ...but not with the default window
    resp = await client.get("/api/activity/family/recent")
    assert "old-ach" not in [e["achievement_name"] for e in resp.json()["events"]]


async def test_window_and_limit_are_clamped(db_conn, client):
    await _unlock(db_conn, "parent", "ancient", NOW - timedelta(days=200))
    # days=9999 clamps to 90, so a 200-day-old unlock stays out; days=0 clamps to 1
    resp = await client.get("/api/activity/family/recent", params={"days": 9999})
    assert resp.status_code == 200
    assert resp.json()["events"] == []
    await _unlock(db_conn, "parent", "fresh", NOW - timedelta(hours=1))
    resp = await client.get("/api/activity/family/recent", params={"days": 0, "limit": 0})
    assert resp.status_code == 200
    assert [e["achievement_name"] for e in resp.json()["events"]] == ["fresh"]


async def test_family_gate_and_identity(db_conn, client):
    await _unlock(db_conn, "parent", "mine", NOW - timedelta(days=1))
    await _unlock(db_conn, "kid", "theirs", NOW - timedelta(days=2))
    await _unlock(db_conn, "stranger", "hidden", NOW - timedelta(days=1))

    resp = await client.get("/api/activity/family/recent")
    events = resp.json()["events"]
    names = [e["achievement_name"] for e in events]
    assert names == ["mine", "theirs"]  # stranger never opted in
    by_name = {e["achievement_name"]: e for e in events}
    assert by_name["mine"]["is_you"] is True
    assert by_name["mine"]["username"] == "parent"
    assert by_name["theirs"]["is_you"] is False
    assert by_name["theirs"]["display_name"] == "Kiddo"
    # shape matches the polling feed so the frontend can share the type
    assert set(by_name["mine"]) >= {
        "unlocked_at", "game_name", "platform", "platform_game_id",
        "achievement_name", "icon_url", "points", "username", "is_you",
    }


async def test_unlocked_flag_false_is_not_reported(db_conn, client):
    await _unlock(db_conn, "parent", "locked", NOW - timedelta(hours=1))
    await db_conn.execute(
        "UPDATE user_achievements SET unlocked = FALSE WHERE achievement_id IN"
        " (SELECT id FROM achievements WHERE platform_ach_id = 'locked')"
    )
    await db_conn.commit()
    resp = await client.get("/api/activity/family/recent")
    assert resp.json()["events"] == []


async def test_anonymous_is_unauthorized(client):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as anon:
        resp = await anon.get("/api/activity/family/recent")
    assert resp.status_code in (401, 403)
