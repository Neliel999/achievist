"""Tests for the RetroAchievements platform's fetch() contract (issue #102).

The platform module is DB-free since the #102 migration: fetch() takes the
account, the earned-count snapshot from last sync ("known") and a progress
reporter, and returns a SyncResult. HTTP is injected by replacing the
module's make_client with one built on httpx.MockTransport — recorded
request/response shapes only, no network and no database. The last test
exercises run_platform_sync against a real database.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.platforms import retroachievements as ra
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.retroachievements import RetroAchievementsPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {
    "user_id": 1,
    "external_id": "target",
    "credentials": {"username": "owner", "api_key": "sekrit"},
}

_COMPLETION = {
    "Results": [{
        "GameID": 123,
        "Title": "Sonic the Hedgehog",
        "ImageIcon": "/Images/001234.png",
        "NumAwardedToUser": 2,
        "MaxPossible": 3,
    }],
}

_DETAIL = {
    "Achievements": {
        "5": {"Title": "Champion", "Description": "Win the game",
              "BadgeName": "/Badges/00005.png", "Points": 10, "TrueRatio": 25,
              "DateEarned": "2026-01-02 03:04:05"},
        "6": {"Title": "Speedrun", "Description": "Beat it fast",
              "BadgeName": "/Badges/00006.png", "Points": 5, "TrueRatio": 0,
              "DateEarned": None},
    },
}


def _patch_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        ra, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _routes(completion=_COMPLETION, detail=_DETAIL, calls=None, detail_status=200):
    """A handler serving the two RA endpoints, recording every request."""
    if calls is None:
        calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path, dict(request.url.params)))
        if "API_GetUserCompletionProgress" in request.url.path:
            return httpx.Response(200, json=completion)
        return httpx.Response(detail_status, json=detail)

    return handler, calls


async def test_fetch_maps_games_and_achievements(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await RetroAchievementsPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert len(result.games) == 1
    game = result.games[0]
    assert game.platform_app_id == "123"
    assert game.name == "Sonic the Hedgehog"
    assert game.icon_url == "https://retroachievements.org/Images/001234.png"
    assert game.total_achievements == 3
    assert game.earned == 2

    assert len(game.achievements) == 2
    earned = game.achievements[0]
    assert earned.platform_ach_id == "5"
    assert earned.unlocked is True
    assert earned.unlocked_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert earned.icon_url == "https://retroachievements.org/Badges/00005.png"
    assert earned.points == 10
    assert earned.rarity_pct == 25
    locked = game.achievements[1]
    assert locked.unlocked is False
    assert locked.unlocked_at is None
    assert locked.rarity_pct is None  # TrueRatio 0 -> None, matching the old upsert

    assert sink == {"games_seen": 1, "achievements_synced": 2}
    # auth params ride on every request, and the target user is the account's
    # external_id ("target"), not the API-key owner ("owner")
    assert all(p["z"] == "owner" and p["y"] == "sekrit" for _, p in calls)
    assert all(p["u"] == "target" for _, p in calls)


async def test_fetch_skips_detail_for_unchanged_games(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"123": {"earned": 2, "stored": 2}})
    sink = {}

    result = await RetroAchievementsPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    # only the completion call happened — no detail round-trip
    assert [path for path, _ in calls] == ["/API/API_GetUserCompletionProgress.php"]
    assert result.games[0].achievements == []  # empty = "leave stored achievements alone"
    assert sink == {"games_seen": 1}  # achievements_synced must NOT tick on a skipped detail


async def test_fetch_keeps_game_when_detail_request_fails(monkeypatch):
    handler, _ = _routes(detail_status=500)
    _patch_http(monkeypatch, handler)

    result = await RetroAchievementsPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert len(result.games) == 1
    assert result.games[0].achievements == []


async def test_fetch_falls_back_to_key_owner_as_target(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    account = {"user_id": 1, "external_id": "", "credentials": _ACCOUNT["credentials"]}

    platform = RetroAchievementsPlatform()
    assert await platform.external_id_for(account) == "owner"
    await platform.fetch(account, KnownSyncState(), ProgressReporter({}))

    assert all(p["u"] == "owner" for _, p in calls)


@requires_db
async def test_run_platform_sync_persists_sync_result(monkeypatch, db_conn):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "tester", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}

    platform = RetroAchievementsPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn,
        "SELECT la.id FROM linked_accounts la WHERE la.platform = 'retroachievements'",
    )
    assert linked, "linked account row missing"

    pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'retroachievements' AND platform_app_id = '123'",
    )
    assert pg["name"] == "Sonic the Hedgehog"
    assert pg["total_achievements"] == 3

    ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", pg["id"])
    assert ug["linked_account_id"] == linked["id"]
    assert ug["earned_achievements"] == 2
    assert ug["total_achievements"] == 3

    achievements = await fetch(
        db_conn, "SELECT * FROM achievements WHERE platform_game_id = %s ORDER BY id", pg["id"],
    )
    assert [a["platform_ach_id"] for a in achievements] == ["5", "6"]
    assert achievements[0]["rarity_pct"] == 25

    unlocks = await fetch(
        db_conn,
        "SELECT ua.*, a.platform_ach_id FROM user_achievements ua "
        "JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        pg["id"],
    )
    assert [u["unlocked"] for u in unlocks] == [True, False]
    assert unlocks[0]["unlocked_at"] is not None
    assert progress == {"games_seen": 1, "achievements_synced": 2}


_ROWS_SQL = (
    "SELECT a.id, a.platform_ach_id, a.name, a.description, a.icon_url, "
    "a.points, a.rarity_pct, ua.unlocked, ua.unlocked_at "
    "FROM achievements a LEFT JOIN user_achievements ua ON ua.achievement_id = a.id "
    "WHERE a.platform_game_id = %s ORDER BY a.id"
)


@requires_db
async def test_second_sync_skips_detail_and_leaves_rows_untouched(monkeypatch, db_conn):
    """The persist contract this migration introduces: an empty achievements
    list means "unchanged since last sync" — no detail round-trip, and the
    stored achievement/unlock rows must come back byte-identical, not be
    rewritten or pruned."""
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "tester2", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}
    platform = RetroAchievementsPlatform()
    await run_platform_sync(platform, account, db_conn)

    detail_calls = [p for p, _ in calls if "API_GetGameInfoAndUserProgress" in p]
    assert len(detail_calls) == 1  # first sync fetched the detail page
    pg = await fetchrow(
        db_conn,
        "SELECT id FROM platform_games WHERE platform = 'retroachievements' AND platform_app_id = '123'",
    )
    before = await fetch(db_conn, _ROWS_SQL, pg["id"])

    second = RetroAchievementsPlatform()
    second_progress = {}
    await run_platform_sync(second, account, db_conn, second_progress)

    # the skip was decided from the DB earned-count snapshot: no new detail
    # request, no achievements_synced tick
    assert [p for p, _ in calls if "API_GetGameInfoAndUserProgress" in p] == detail_calls
    assert second_progress == {"games_seen": 1}
    # and persist left the stored rows alone
    assert await fetch(db_conn, _ROWS_SQL, pg["id"]) == before
