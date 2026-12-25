"""
DB-backed contract tests for the six statistics-router routes after their
conversion to response models (issue #96): every served body validates against
the declared model in app/schemas/statistics.py, and the key wire details are
pinned (date serialization, Z-suffix datetimes, family events keeping their
stored "+00:00" string).
"""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import auth
from app.db.repositories.accounts import upsert_account
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.db.repositories.users import create_user, update_user_profile
from app.main import app
from app.schemas.statistics import (
    Activity,
    ChaseListItem,
    FamilyActivityResponse,
    MilestonesResponse,
    PlatformGameStats,
    Stats,
)
from app.sync import SyncService
from tests.conftest import requires_db
from tests.test_statistics import _login, _seed_game, _seed_unlock

pytestmark = requires_db


@pytest.fixture(autouse=True)
def sync_service(monkeypatch):
    """A fresh SyncService on app.state per test, so the family-activity route
    under test reads the same buffer the test seeds."""
    service = SyncService()
    monkeypatch.setattr(app.state, "sync_service", service)
    return service


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _seed_rich_library(db_conn, client):
    """Two games with timestamped unlocks a few days ago (inside the 53-week
    heatmap window), one of them mastered, one still in progress with a
    locked rare achievement for the chase list."""
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    day = (datetime.now(timezone.utc) - timedelta(days=3)).date()
    t1 = datetime(day.year, day.month, day.day, 9, tzinfo=timezone.utc)
    t2 = datetime(day.year, day.month, day.day, 15, tzinfo=timezone.utc)
    game = await _seed_game(db_conn, acct, "a", earned=2, total=2, name="Anniversary")
    await _seed_unlock(db_conn, acct, game, "u1", rarity=2.0, points=10, unlocked_at=t1)
    await _seed_unlock(db_conn, acct, game, "u2", rarity=0.5, points=20, unlocked_at=t2)
    game2 = await upsert_platform_game(db_conn, "steam", "b", "Game b", None, 2)
    await upsert_user_game(db_conn, acct, game2, 30, 1, 2, last_played_at=t1)
    await _seed_unlock(db_conn, acct, game2, "locked1", rarity=0.1, points=50, unlocked=False)
    await db_conn.commit()
    return user_id, day


async def test_statistics_body_validates_against_stats(db_conn, client):
    _, day = await _seed_rich_library(db_conn, client)
    resp = await client.get("/api/statistics")
    assert resp.status_code == 200
    body = resp.json()
    Stats.model_validate(body)
    g = body["general"]
    assert set(g) == set(Stats.model_fields["general"].annotation.model_fields)
    assert g["best_day"] == day.isoformat()     # date, unchanged format
    assert g["daily_max"] == 2
    assert g["unlocked"] == 3
    assert g["games_total"] == 2
    assert g["mastered"] == 1
    assert body["progression"][0]["month"] == day.replace(day=1).isoformat()
    assert body["rarity"][0] == {"tier": "Legendary", "cnt": 1}
    assert [d["bracket"] for d in body["completion_dist"]] == ["0%", "1-25%", "26-50%", "51-75%", "76-99%", "100%"]
    assert body["platforms"] == [{"platform": "steam", "earned": 3}]
    # datetimes in on_this_day serialize with Z for UTC (response model)
    assert body["on_this_day"] == [] or body["on_this_day"][0]["unlocked_at"].endswith("Z")


async def test_milestones_body_validates(db_conn, client):
    user_id, _ = await _seed_rich_library(db_conn, client)
    resp = await client.get("/api/milestones")
    assert resp.status_code == 200
    body = resp.json()
    MilestonesResponse.model_validate(body)
    # three unlocks reach no achievement milestone (the smallest is 100)
    assert body["achievements"]["reached"] == []
    assert body["achievements"]["next"]["threshold"] == 100
    assert body["achievements"]["next"]["current"] == 3
    # the mastered game crosses the 1-mastered milestone, and mastered
    # entries must NOT gain an achievement_name key on the wire
    assert [m["threshold"] for m in body["mastered"]["reached"]] == [1]
    assert all("achievement_name" not in m for m in body["mastered"]["reached"])
    assert body["mastered"]["reached"][0]["reached_at"].endswith("Z")
    # and with 100+ unlocks the achievement track does carry achievement_name
    acct = await upsert_account(db_conn, user_id, "steam", "999", {})
    game3 = await upsert_platform_game(db_conn, "steam", "c", "Grinder", None, 100)
    await upsert_user_game(db_conn, acct, game3, 0, 100, 100)
    for i in range(100):
        await _seed_unlock(db_conn, acct, game3, f"g{i}", points=10,
                           unlocked_at=datetime(2026, 1, 1, i % 24, i // 24, tzinfo=timezone.utc))
    await db_conn.commit()
    body = (await client.get("/api/milestones")).json()
    MilestonesResponse.model_validate(body)
    assert [m["threshold"] for m in body["achievements"]["reached"]] == [100]
    assert "achievement_name" in body["achievements"]["reached"][0]
    assert body["achievements"]["reached"][0]["reached_at"].endswith("Z")


async def test_chase_list_body_validates(db_conn, client):
    await _seed_rich_library(db_conn, client)
    resp = await client.get("/api/chase-list")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    ChaseListItem.model_validate(rows[0])
    assert set(rows[0]) == set(ChaseListItem.model_fields)
    assert rows[0]["platform_ach_id"] == "locked1"
    assert rows[0]["rarity_pct"] == 0.1


async def test_activity_body_validates(db_conn, client):
    _, day = await _seed_rich_library(db_conn, client)
    resp = await client.get("/api/activity")
    assert resp.status_code == 200
    body = resp.json()
    Activity.model_validate(body)
    assert body["heatmap"] == [{"day": day.isoformat(), "count": 2}]
    assert body["longest_streak"] == 1
    assert body["feed"][0]["day"] == day.isoformat()
    assert body["feed"][0]["count"] == 2
    assert isinstance(body["feed"][0]["icons"], list)


async def test_platform_games_body_validates(db_conn, client):
    await _seed_rich_library(db_conn, client)
    resp = await client.get("/api/statistics/platform/steam")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 2
    for r in rows:
        PlatformGameStats.model_validate(r)
    assert set(rows[0]) == set(PlatformGameStats.model_fields)
    by_name = {r["name"]: r for r in rows}
    assert by_name["Anniversary"]["completion_pct"] == 100.0
    assert by_name["Game b"]["earned_achievements"] == 1


async def test_family_activity_body_validates_and_keeps_stored_timestamp_string(db_conn, client, sync_service):
    user_id, _ = await _seed_rich_library(db_conn, client)
    kid = await create_user(db_conn, "kid", auth.hash_password("kidpassword1"))
    await update_user_profile(db_conn, kid["id"], "Kiddo", None, True)
    await db_conn.commit()
    when = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    sync_service.record_unlock_events([{
        "achievement_name": "kids-win", "icon_url": None, "points": 10,
        "game_name": "Some Game", "platform": "steam", "platform_game_id": 1,
        "unlocked_at": when,
    }], user_id=kid["id"])

    resp = await client.get("/api/activity/family")
    assert resp.status_code == 200
    body = resp.json()
    FamilyActivityResponse.model_validate(body)
    assert body["you_share"] is False
    event = body["events"][0]
    event_model = FamilyActivityResponse.model_fields["events"].annotation.__args__[0]
    assert set(event) == set(event_model.model_fields)
    assert event["user_id"] == kid["id"]          # the stored event key survives
    assert event["username"] == "kid"
    assert event["is_you"] is False
    # unlocked_at stays the exact string the event store holds ("+00:00"),
    # not rewritten to Z — pinned so the asymmetry is deliberate
    assert event["unlocked_at"] == when.isoformat() == "2026-01-01T12:00:00+00:00"
