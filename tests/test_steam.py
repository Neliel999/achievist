"""Tests for the Steam platform's fetch() contract (issue #102).

The platform module is DB-free since the #102 migration: fetch() takes the
account, the earned-count snapshot from last sync ("known") and a progress
reporter, and returns a SyncResult. HTTP is injected by replacing the
module's make_client with one built on httpx.MockTransport — recorded
request/response shapes only, no network and no database. The DB-backed
tests exercise run_platform_sync end to end.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.platforms import steam as steam_mod
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.steam import SteamPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {
    "user_id": 1,
    "external_id": "76561198000000001",
    "credentials": {"api_key": "sekrit"},
}

_OWNED = {
    "response": {
        "games": [
            {"appid": 10, "name": "Alpha", "img_icon_url": "hash10",
             "playtime_forever": 125, "rtime_last_played": 1700000000},
            {"appid": 20},  # no name / icon / playtime / rtime -> fallbacks
            {"appid": 30, "name": "Gamma", "img_icon_url": "hash30"},
        ]
    }
}

# (status, body) per appid: 20 returns 404, 30 reports success=false.
_ACHIEVEMENTS = {
    "10": (200, {"playerstats": {"success": 1, "achievements": [
        {"apiname": "ACH_ONE", "achieved": 1, "unlocktime": 1700000100},
        {"apiname": "ACH_TWO", "achieved": 0},
    ]}}),
    "30": (200, {"playerstats": {"success": 0}}),
}

_SCHEMA = {"game": {"availableGameStats": {"achievements": [
    {"name": "ACH_ONE", "displayName": "First", "description": "Do it",
     "icon": "https://icon/one.png"},
    {"name": "ACH_TWO", "displayName": "", "description": None, "icon": None},
]}}}

_GLOBAL = {"achievementpercentages": {"achievements": [
    {"name": "ACH_ONE", "percent": 42.5},
]}}


def _patch_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        steam_mod, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _routes(achievements=None, schema=_SCHEMA, global_pct=_GLOBAL,
            schema_status=200, global_status=200, owned=_OWNED,
            owned_status=200, calls=None):
    """A handler serving the four Steam endpoints, recording every request."""
    if achievements is None:
        achievements = _ACHIEVEMENTS
    if calls is None:
        calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append((request.url.path, params))
        if "GetOwnedGames" in request.url.path:
            return httpx.Response(owned_status, json=owned)
        if "GetPlayerAchievements" in request.url.path:
            status, body = achievements.get(params["appid"], (404, {}))
            return httpx.Response(status, json=body)
        if "GetSchemaForGame" in request.url.path:
            return httpx.Response(schema_status, json=schema)
        return httpx.Response(global_status, json=global_pct)

    return handler, calls


async def test_fetch_maps_games_and_achievements(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await SteamPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert [g.platform_app_id for g in result.games] == ["10", "20", "30"]

    game = result.games[0]
    assert game.name == "Alpha"
    assert game.icon_url == (
        "https://media.steampowered.com/steamcommunity/public/images/apps/10/hash10.jpg"
    )
    assert game.playtime_minutes == 125
    assert game.last_played_at == datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
    assert game.total_achievements == 2
    assert game.earned == 1

    assert len(game.achievements) == 2
    earned = game.achievements[0]
    assert earned.platform_ach_id == "ACH_ONE"
    assert earned.name == "First"
    assert earned.description == "Do it"
    assert earned.icon_url == "https://icon/one.png"
    assert earned.points is None
    assert earned.rarity_pct == 42.5
    assert earned.unlocked is True
    assert earned.unlocked_at == datetime(2023, 11, 14, 22, 15, 0, tzinfo=timezone.utc)
    locked = game.achievements[1]
    assert locked.platform_ach_id == "ACH_TWO"
    assert locked.name == "ACH_TWO"  # empty displayName -> api_name fallback
    assert locked.description is None
    assert locked.icon_url is None
    assert locked.rarity_pct is None  # absent from global percentages -> None
    assert locked.unlocked is False
    assert locked.unlocked_at is None

    # app 20: player-achievements request 404 -> zeroed game, no details
    failed = result.games[1]
    assert failed.name == "App 20"
    assert failed.icon_url is None
    assert failed.playtime_minutes == 0
    assert failed.last_played_at is None
    assert failed.total_achievements == 0
    assert failed.earned == 0
    assert failed.achievements == []

    # app 30: playerstats success=false -> zeroed game, no details
    unsuccessful = result.games[2]
    assert unsuccessful.name == "Gamma"
    assert unsuccessful.icon_url == (
        "https://media.steampowered.com/steamcommunity/public/images/apps/30/hash30.jpg"
    )
    assert unsuccessful.total_achievements == 0
    assert unsuccessful.earned == 0
    assert unsuccessful.achievements == []

    assert sink == {"games_seen": 3, "achievements_synced": 2}

    paths = [p for p, _ in calls]
    assert paths == [
        "/IPlayerService/GetOwnedGames/v1/",
        "/ISteamUserStats/GetPlayerAchievements/v1/",
        "/ISteamUserStats/GetSchemaForGame/v2/",
        "/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
        "/ISteamUserStats/GetPlayerAchievements/v1/",
        "/ISteamUserStats/GetPlayerAchievements/v1/",
    ]
    owned_params = calls[0][1]
    assert owned_params == {
        "key": "sekrit",
        "steamid": "76561198000000001",
        "include_appinfo": "1",
        "include_played_free_games": "1",
    }
    player_params = [p for path, p in calls if "GetPlayerAchievements" in path]
    assert [p["appid"] for p in player_params] == ["10", "20", "30"]
    assert all(
        p["key"] == "sekrit" and p["steamid"] == "76561198000000001" and p["l"] == "en"
        for p in player_params
    )
    schema_params = calls[2][1]
    assert schema_params == {"key": "sekrit", "appid": "10", "l": "en"}
    global_params = calls[3][1]
    assert global_params == {"gameid": "10"}  # global endpoint carries no key


async def test_fetch_skips_detail_for_unchanged_games(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"10": {"earned": 1, "stored": 2}})
    sink = {}

    result = await SteamPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    # only owned-games + per-game progress calls — no schema/global round-trip
    paths = [p for p, _ in calls]
    assert all("GetSchemaForGame" not in p and "GlobalAchievement" not in p for p in paths)
    assert len(paths) == 4
    assert result.games[0].achievements == []  # empty = "leave stored achievements alone"
    assert result.games[0].total_achievements == 2
    assert result.games[0].earned == 1
    assert sink == {"games_seen": 3}  # achievements_synced must NOT tick on a skip


async def test_fetch_resyncs_when_earned_changed(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"10": {"earned": 0, "stored": 2}})
    sink = {}

    result = await SteamPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    assert len(result.games[0].achievements) == 2
    assert any("GetSchemaForGame" in p for p, _ in calls)
    assert sink == {"games_seen": 3, "achievements_synced": 2}


async def test_fetch_tolerates_schema_and_global_failures(monkeypatch):
    handler, _ = _routes(schema_status=500, global_status=500)
    _patch_http(monkeypatch, handler)

    result = await SteamPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    achievements = result.games[0].achievements
    assert len(achievements) == 2
    assert all(a.name == a.platform_ach_id for a in achievements)
    assert all(a.description is None and a.icon_url is None and a.rarity_pct is None
               for a in achievements)
    assert [a.unlocked for a in achievements] == [True, False]


async def test_fetch_raises_when_owned_games_request_fails(monkeypatch):
    handler, calls = _routes(owned_status=403)
    _patch_http(monkeypatch, handler)
    sink = {}

    with pytest.raises(httpx.HTTPStatusError):
        await SteamPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert len(calls) == 1  # raise_for_status aborts before any game sync
    assert sink == {}


async def test_fetch_falls_back_to_config_api_key(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    monkeypatch.setattr(config, "STEAM_API_KEY", "cfgkey")
    account = {"user_id": 1, "external_id": "76561198000000001", "credentials": {}}

    await SteamPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    keyed = [p for _, p in calls if "key" in p]
    assert keyed and all(p["key"] == "cfgkey" for p in keyed)
    assert all("key" not in p for path, p in calls if "GlobalAchievement" in path)


@requires_db
async def test_run_platform_sync_persists_sync_result(monkeypatch, db_conn):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "steamtester", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}

    platform = SteamPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn,
        "SELECT id, external_id FROM linked_accounts WHERE platform = 'steam'",
    )
    assert linked, "linked account row missing"
    assert linked["external_id"] == "76561198000000001"

    pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'steam' AND platform_app_id = '10'",
    )
    assert pg["name"] == "Alpha"
    assert pg["icon_url"] == (
        "https://media.steampowered.com/steamcommunity/public/images/apps/10/hash10.jpg"
    )
    assert pg["total_achievements"] == 2

    ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", pg["id"])
    assert ug["linked_account_id"] == linked["id"]
    assert ug["earned_achievements"] == 1
    assert ug["total_achievements"] == 2
    assert ug["playtime_minutes"] == 125
    assert ug["last_played_at"] == datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)

    achievements = await fetch(
        db_conn, "SELECT * FROM achievements WHERE platform_game_id = %s ORDER BY id", pg["id"],
    )
    assert [a["platform_ach_id"] for a in achievements] == ["ACH_ONE", "ACH_TWO"]
    assert achievements[0]["name"] == "First"
    assert achievements[0]["description"] == "Do it"
    assert achievements[0]["icon_url"] == "https://icon/one.png"
    assert achievements[0]["rarity_pct"] == 42.5
    assert achievements[1]["name"] == "ACH_TWO"
    assert achievements[1]["rarity_pct"] is None

    unlocks = await fetch(
        db_conn,
        "SELECT ua.*, a.platform_ach_id FROM user_achievements ua "
        "JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        pg["id"],
    )
    assert [u["unlocked"] for u in unlocks] == [True, False]
    assert unlocks[0]["unlocked_at"] == datetime(2023, 11, 14, 22, 15, 0, tzinfo=timezone.utc)
    assert unlocks[1]["unlocked_at"] is None

    # failed-progress games still persisted with zeroed counts
    pg20 = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'steam' AND platform_app_id = '20'",
    )
    assert pg20["name"] == "App 20"
    assert pg20["total_achievements"] == 0
    ug20 = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", pg20["id"])
    assert (ug20["earned_achievements"], ug20["total_achievements"], ug20["playtime_minutes"]) == (0, 0, 0)
    assert ug20["last_played_at"] is None

    assert progress == {"games_seen": 3, "achievements_synced": 2}


_ROWS_SQL = (
    "SELECT a.id, a.platform_ach_id, a.name, a.description, a.icon_url, "
    "a.points, a.rarity_pct, ua.unlocked, ua.unlocked_at "
    "FROM achievements a LEFT JOIN user_achievements ua ON ua.achievement_id = a.id "
    "WHERE a.platform_game_id = %s ORDER BY a.id"
)


@requires_db
async def test_second_sync_skips_detail_and_leaves_rows_untouched(monkeypatch, db_conn):
    """The earned-count snapshot read from the DB by build_fetch_known must trigger
    the fetch's skip: no schema/global round-trip, no achievements_synced
    tick, and stored achievement/unlock rows come back untouched."""
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "steamtester2", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}
    platform = SteamPlatform()
    await run_platform_sync(platform, account, db_conn)

    detail_calls = [
        (p, params) for p, params in calls
        if "GetSchemaForGame" in p or "GlobalAchievement" in p
    ]
    assert len(detail_calls) == 2  # first sync fetched schema + global for app 10
    pg = await fetchrow(
        db_conn,
        "SELECT id FROM platform_games WHERE platform = 'steam' AND platform_app_id = '10'",
    )
    before = await fetch(db_conn, _ROWS_SQL, pg["id"])

    second = SteamPlatform()
    second_progress = {}
    await run_platform_sync(second, account, db_conn, second_progress)

    after_details = [
        (p, params) for p, params in calls
        if "GetSchemaForGame" in p or "GlobalAchievement" in p
    ]
    assert after_details == detail_calls
    assert second_progress == {"games_seen": 3}
    assert await fetch(db_conn, _ROWS_SQL, pg["id"]) == before
