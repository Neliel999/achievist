"""Tests for the Roblox platform's fetch() contract (issue #102).

Same shape as tests/test_retroachievements.py: the platform module is DB-free,
fetch() takes the account, the earned-count snapshot from last sync ("known")
and a progress reporter, and returns a SyncResult. HTTP is injected by
replacing the module's make_client with one built on httpx.MockTransport —
recorded request/response shapes only, no network, no database. The last
test exercises run_platform_sync against a real database.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.platforms import roblox
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.roblox import RobloxPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {"user_id": 1, "external_id": "mayberts"}

_USERNAMES = {"data": [{"id": 42, "name": "mayberts"}]}

_EARNED_BADGES = {
    "data": [{
        "id": 1, "name": "First Steps", "description": "Do the thing",
        "awardingUniverse": {"id": 100, "name": "Cool Game", "rootPlaceId": 200},
    }],
    "nextPageCursor": None,
}

_AWARDED_DATES = {"data": [{"badgeId": 1, "awardedDate": "2024-01-01T00:00:00.000Z"}]}

_UNIVERSE_BADGES = {
    "data": [
        {"id": 1, "name": "First Steps", "description": "Do the thing"},
        {"id": 2, "name": "Secret Badge", "description": "Locked"},
    ],
    "nextPageCursor": None,
}

_ICONS = {"data": [{"targetId": 1, "imageUrl": "https://cdn/1.png"}]}


def _patch_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        roblox, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _routes(calls=None, usernames=_USERNAMES, earned=_EARNED_BADGES,
            universe_badges=_UNIVERSE_BADGES, icons=_ICONS):
    """A handler serving the Roblox endpoints, recording every request."""
    if calls is None:
        calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append((request.method, path, dict(request.url.params)))
        if path.endswith("/usernames/users"):
            return httpx.Response(200, json=usernames)
        if path.endswith("/badges/awarded-dates"):
            return httpx.Response(200, json=_AWARDED_DATES)
        if path.endswith("/users/42/badges"):
            return httpx.Response(200, json=earned)
        if path.endswith("/universes/100/badges"):
            return httpx.Response(200, json=universe_badges)
        if path.endswith("/badges/icons"):
            return httpx.Response(200, json=icons)
        raise AssertionError(f"unexpected request: {request.url}")

    return handler, calls


async def test_fetch_maps_games_and_achievements(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await RobloxPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert len(result.games) == 1
    game = result.games[0]
    assert game.platform_app_id == "100"
    assert game.name == "Cool Game"
    assert game.icon_url is None
    assert game.total_achievements == 2
    assert game.earned == 1
    assert game.store_id == "200"

    assert len(game.achievements) == 2
    by_id = {a.platform_ach_id: a for a in game.achievements}
    earned = by_id["1"]
    assert earned.name == "First Steps"
    assert earned.description == "Do the thing"
    assert earned.icon_url == "https://cdn/1.png"
    assert earned.points is None
    assert earned.rarity_pct is None
    assert earned.unlocked is True
    assert earned.unlocked_at == datetime(2024, 1, 1, tzinfo=timezone.utc)
    locked = by_id["2"]
    assert locked.name == "Secret Badge"
    assert locked.description == "Locked"
    assert locked.icon_url is None
    assert locked.unlocked is False
    assert locked.unlocked_at is None

    assert sink == {"games_seen": 1, "achievements_synced": 2}
    assert [(method, path) for method, path, _ in calls] == [
        ("POST", "/v1/usernames/users"),
        ("GET", "/v1/users/42/badges"),
        ("GET", "/v1/users/42/badges/awarded-dates"),
        ("GET", "/v1/universes/100/badges"),
        ("GET", "/v1/badges/icons"),
    ]
    assert calls[2][2]["badgeIds"] == "1"
    assert calls[4][2] == {"badgeIds": "1,2", "size": "150x150", "format": "Png"}


async def test_fetch_skips_details_when_nothing_changed(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"100": {"earned": 1, "stored": 2}})
    sink = {}

    result = await RobloxPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    # the game row still comes back with its counts, but the icon/detail
    # round-trip is skipped and achievements are left alone (empty list)
    assert len(result.games) == 1
    game = result.games[0]
    assert game.total_achievements == 2
    assert game.earned == 1
    assert game.store_id == "200"
    assert game.achievements == []
    assert sink == {"games_seen": 1}  # achievements_synced must NOT tick on a skip
    assert [path for _, path, _ in calls] == [
        "/v1/usernames/users",
        "/v1/users/42/badges",
        "/v1/users/42/badges/awarded-dates",
        "/v1/universes/100/badges",
    ]


async def test_fetch_resyncs_when_stored_count_is_behind(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"100": {"earned": 1, "stored": 1}})
    sink = {}

    result = await RobloxPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    assert len(result.games[0].achievements) == 2
    assert sink == {"games_seen": 1, "achievements_synced": 2}
    assert any(path.endswith("/badges/icons") for _, path, _ in calls)


async def test_fetch_raises_for_unknown_username(monkeypatch):
    handler, calls = _routes(usernames={"data": []})
    _patch_http(monkeypatch, handler)
    sink = {}

    with pytest.raises(RuntimeError, match="Roblox username not found: mayberts"):
        await RobloxPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert sink == {}
    assert [path for _, path, _ in calls] == ["/v1/usernames/users"]


async def test_fetch_returns_no_games_when_no_earned_badges(monkeypatch):
    handler, calls = _routes(earned={"data": [], "nextPageCursor": None})
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await RobloxPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert result.games == []
    assert sink == {}
    assert [path for _, path, _ in calls] == [
        "/v1/usernames/users",
        "/v1/users/42/badges",
    ]


@requires_db
async def test_run_platform_sync_persists_sync_result(monkeypatch, db_conn):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "robloxparent", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}

    platform = RobloxPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn,
        "SELECT la.id, la.external_id FROM linked_accounts la WHERE la.platform = 'roblox'",
    )
    assert linked and linked["external_id"] == "mayberts"

    pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'roblox' AND platform_app_id = '100'",
    )
    assert pg["name"] == "Cool Game"
    assert pg["total_achievements"] == 2
    assert pg["store_id"] == "200"

    ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", pg["id"])
    assert ug["linked_account_id"] == linked["id"]
    assert ug["earned_achievements"] == 1
    assert ug["total_achievements"] == 2
    assert ug["playtime_minutes"] == 0

    achievements = await fetch(
        db_conn,
        "SELECT * FROM achievements WHERE platform_game_id = %s ORDER BY platform_ach_id",
        pg["id"],
    )
    assert [a["platform_ach_id"] for a in achievements] == ["1", "2"]
    assert achievements[0]["name"] == "First Steps"
    assert achievements[0]["description"] == "Do the thing"
    assert achievements[0]["icon_url"] == "https://cdn/1.png"
    assert achievements[0]["points"] is None
    assert achievements[0]["rarity_pct"] is None
    assert achievements[1]["name"] == "Secret Badge"
    assert achievements[1]["icon_url"] is None

    unlocks = await fetch(
        db_conn,
        "SELECT ua.*, a.platform_ach_id FROM user_achievements ua "
        "JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        pg["id"],
    )
    assert [u["unlocked"] for u in unlocks] == [True, False]
    assert unlocks[0]["unlocked_at"] is not None
    assert unlocks[1]["unlocked_at"] is None
    assert progress == {"games_seen": 1, "achievements_synced": 2}
