"""
DB-backed contract tests for the JSON routes of app/routers/ops.py after
their conversion to response models (issue #96): /api/sync/progress,
/api/unlocks/recent, POST /api/sync, GET+POST /api/backups, /api/export.
The live in-memory sync state and the backup filesystem are monkeypatched;
the binary /api/backups/{filename} routes stay untyped on purpose (the
non-JSON exemption is tracked under epic #110).
"""

from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app import auth, backup, jobs
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.ops import (
    BackupsResponse,
    CreateBackupResponse,
    RecentUnlocksResponse,
    SyncProgress,
    SyncTriggerResponse,
    UserExport,
)
from app.sync import SyncService
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture(autouse=True)
def sync_service(monkeypatch):
    """A fresh SyncService on app.state per test: the routes under test read
    the same instance the test seeds — no module-global sync state involved."""
    service = SyncService()
    monkeypatch.setattr(app.state, "sync_service", service)
    return service


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username="parent", is_admin=True) -> int:
    user = await create_user(db_conn, username, auth.hash_password("parentpassword1"), is_admin=is_admin)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": username, "password": "parentpassword1"})
    return user["id"]


async def test_sync_progress_validates_and_scopes_accounts(db_conn, client, sync_service):
    user_id = await _login(db_conn, client)
    sync_service._progress.update({
        "running": True,
        "started_at": "2026-12-18T10:00:00+00:00",
        "accounts": {
            "1": {"account_id": 1, "platform": "steam", "display_name": "Mine",
                  "user_id": user_id, "status": "ok", "games_seen": 3,
                  "achievements_synced": 2, "error": None},
            "2": {"account_id": 2, "platform": "xbox", "display_name": "Theirs",
                  "user_id": 999, "status": "error", "games_seen": 0,
                  "achievements_synced": 0, "error": "boom"},
        },
    })
    resp = await client.get("/api/sync/progress")
    assert resp.status_code == 200
    body = resp.json()
    SyncProgress.model_validate(body)
    # admin sees every account
    assert set(body["accounts"]) == {"1", "2"}
    # started_at stays the stored "+00:00" string
    assert body["started_at"] == "2026-12-18T10:00:00+00:00"

    # a non-admin only sees their own accounts
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c2:
        await c2.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})
        body = (await c2.get("/api/sync/progress")).json()
        SyncProgress.model_validate(body)
        assert body["accounts"] == {}


async def test_recent_unlocks_validates(db_conn, client, sync_service):
    user_id = await _login(db_conn, client)
    sync_service.record_unlock_events([{
        "achievement_name": "First", "icon_url": None, "points": 10,
        "game_name": "Some Game", "platform": "steam", "platform_game_id": 1,
        "unlocked_at": datetime(2026, 1, 1, 12, tzinfo=timezone.utc),
    }], user_id=user_id)
    resp = await client.get("/api/unlocks/recent")
    assert resp.status_code == 200
    body = resp.json()
    RecentUnlocksResponse.model_validate(body)
    assert len(body["events"]) == 1
    event = body["events"][0]
    assert set(event) == {"user_id", "unlocked_at", "game_name", "platform",
                          "platform_game_id", "achievement_name", "icon_url", "points"}
    assert event["unlocked_at"] == "2026-01-01T12:00:00+00:00"


async def test_trigger_sync_returns_started(db_conn, client, monkeypatch, sync_service):
    await _login(db_conn, client)
    # the fresh sync_service's lock is free, so the trigger is accepted
    assert sync_service.is_running() is False
    spawned = []

    def fake_spawn(coro, name=None):
        coro.close()  # never actually run the sync
        spawned.append(name)

    monkeypatch.setattr(jobs, "spawn", fake_spawn)
    resp = await client.post("/api/sync")
    assert resp.status_code == 202
    assert resp.json() == {"status": "started"}
    SyncTriggerResponse.model_validate(resp.json())
    assert spawned == ["sync:manual"]


async def test_backups_list_and_create_validate(db_conn, client, monkeypatch):
    await _login(db_conn, client)
    monkeypatch.setattr(backup, "list_backups", lambda: [{
        "filename": "pantheon-20260101-000000.dump",
        "size_bytes": 2048,
        "created_at": "2026-01-01T00:00:00+00:00",
    }])
    resp = await client.get("/api/backups")
    assert resp.status_code == 200
    body = resp.json()
    BackupsResponse.model_validate(body)
    assert body["backups"][0]["created_at"] == "2026-01-01T00:00:00+00:00"
    from app import config
    assert body["keep_count"] == config.BACKUP_KEEP_COUNT
    assert body["interval_hours"] == config.BACKUP_INTERVAL_HOURS

    async def fake_create():
        return Path("pantheon-20260102-000000.dump")

    monkeypatch.setattr(backup, "create_backup", fake_create)
    resp = await client.post("/api/backups")
    assert resp.status_code == 201
    assert resp.json() == {"filename": "pantheon-20260102-000000.dump"}
    CreateBackupResponse.model_validate(resp.json())


async def test_export_body_validates(db_conn, client):
    from app.db.repositories.accounts import upsert_account
    from app.db.repositories.achievements import upsert_achievement, upsert_user_achievement
    from app.db.repositories.games import upsert_platform_game, upsert_user_game

    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {"api_key": "super-secret"})
    game = await upsert_platform_game(db_conn, "steam", "1", "Borderlands", None, 3)
    await upsert_user_game(db_conn, acct, game, 120, 2, 3)
    a = await upsert_achievement(db_conn, game, "a1", "First Blood", "desc", None, 10, 5.0)
    await upsert_user_achievement(db_conn, acct, a, True, datetime(2026, 12, 11, 9, tzinfo=timezone.utc))
    await db_conn.commit()

    resp = await client.get("/api/export")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    body = resp.json()
    UserExport.model_validate(body)
    assert set(body) == set(UserExport.model_fields)
    # credentials never leave the server — structurally excluded by the model
    assert "credentials" not in body["accounts"][0]
    assert "api_key" not in str(body["accounts"][0])
    assert body["accounts"][0]["last_synced_at"] is None
    assert body["games"][0]["completion_pct"] == 66.7
    # DB datetimes serialize with Z for UTC (disclosed delta class)
    assert body["exported_at"].endswith("Z")
    assert body["achievements"][0]["unlocked_at"] == "2026-12-11T09:00:00Z"


async def test_ops_routes_require_auth(db_conn, client):
    assert (await client.get("/api/sync/progress")).status_code == 401
    assert (await client.get("/api/unlocks/recent")).status_code == 401
    assert (await client.post("/api/sync")).status_code == 401
    assert (await client.get("/api/backups")).status_code == 401
    assert (await client.post("/api/backups")).status_code == 401
    assert (await client.get("/api/export")).status_code == 401
