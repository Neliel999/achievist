"""Tests for the Wargaming platform's fetch() contract (issue #102).

Same shape as tests/test_retroachievements.py: the platform module is DB-free,
fetch() takes the account, the earned-count snapshot from last sync ("known")
and a progress reporter, and returns a SyncResult. HTTP is injected by
replacing the module's make_client with one built on httpx.MockTransport —
recorded request/response shapes only, no network, no database. The last test
exercises run_platform_sync against a real database.
"""

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.platforms import wargaming as wg
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.wargaming import WargamingPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_NUMERIC_ID = 123456

_ACCOUNT = {
    "user_id": 1,
    "external_id": str(_NUMERIC_ID),
    "credentials": {"app_id": "appid", "region": "eu"},
}

_WOT_ENC = {
    "status": "ok",
    "data": {
        "ach_first": {
            "name": "First Blood", "description": "Kill first",
            "image": "http://cdn.example/wot/1.png",
        },
        "ach_ace": {
            "name": "Ace Tanker", "description": None,
            "image": None, "image_big": "http://cdn.example/wot/2.png",
        },
        "ach_plain": {"name": "Plain", "description": "Locked one"},
    },
}

# WoWS nests its encyclopedia by category ({"battle": {...}, "progress": {...}})
_WOWS_ENC = {
    "data": {
        "battle": {
            "PCH001": {"name": "First Storm", "description": "Win a battle",
                       "image": "http://cdn.example/wows/1.png"},
        },
        "progress": {
            "PCH002": {"name": "Second Wind",
                       "image": None, "image_big": "http://cdn.example/wows/2.png"},
        },
    },
}


def _wot_ach(account_id) -> dict:
    return {
        "data": {
            str(account_id): {
                "achievements": {
                    "ach_first": {"count": 2},
                    "ach_ace": 3,
                    "ach_plain": 0,
                },
            },
        },
    }


def _wows_ach(account_id) -> dict:
    # "battle" carries earned counts, "progress" repeats the keys with 0;
    # the merge takes the max per key so progress never overwrites earned.
    return {
        "data": {
            str(account_id): {
                "battle": {"First Storm": 3, "Second Wind": 0},
                "progress": {"First Storm": 0, "Second Wind": 0},
            },
        },
    }


def _patch_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        wg, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _routes(calls=None, overrides=None, wot_id=_NUMERIC_ID, wows_id=_NUMERIC_ID):
    """A handler serving every Wargaming endpoint, recording every request.

    `calls` records (host, path, params); `overrides` maps a path to
    (status, body) to force errors or alternate payloads.
    """
    if calls is None:
        calls = []
    routes = {
        "/wot/account/list/": {"data": [{"account_id": 111}]},
        "/wows/account/search/": {"data": [{"account_id": 222}]},
        "/wot/encyclopedia/achievements/": _WOT_ENC,
        "/wows/encyclopedia/achievements/": _WOWS_ENC,
        "/wot/account/achievements/": _wot_ach(wot_id),
        "/wows/account/achievements/": _wows_ach(wows_id),
    }
    if overrides:
        routes.update(overrides)

    async def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append((request.url.host, request.url.path, params))
        route = routes[request.url.path]
        if isinstance(route, tuple):
            status, body = route
        else:
            status, body = 200, route
        return httpx.Response(status, json=body)

    return handler, calls


async def test_fetch_maps_both_games_and_achievements(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await WargamingPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert result.removed_platform_app_ids == []
    assert [g.platform_app_id for g in result.games] == ["wot", "wows"]
    wot, wows = result.games

    assert wot.name == "World of Tanks"
    assert wot.icon_url == "https://eu-wotp.wgcdn.co/dcont/fb/image/wot_intro_logo_eng.png"
    assert wot.total_achievements == 3
    assert wot.earned == 2
    by_id = {a.platform_ach_id: a for a in wot.achievements}
    assert list(by_id) == ["ach_first", "ach_ace", "ach_plain"]
    assert by_id["ach_first"].name == "First Blood"
    assert by_id["ach_first"].description == "Kill first"
    assert by_id["ach_first"].icon_url == "https://cdn.example/wot/1.png"
    assert by_id["ach_first"].unlocked is True
    assert by_id["ach_ace"].unlocked is True  # count 3 -> earned
    assert by_id["ach_ace"].icon_url == "https://cdn.example/wot/2.png"  # image_big fallback
    assert by_id["ach_plain"].unlocked is False
    assert by_id["ach_plain"].icon_url is None

    # WoWS encyclopedia flattens nested categories and keys by achievement name;
    # earned merge takes battle=3 over progress=0 so First Storm is unlocked.
    assert wows.name == "World of Warships"
    assert wows.icon_url == "https://eu.wargaming.net/img/wows_logo.png"
    assert wows.total_achievements == 2
    assert wows.earned == 1
    by_name = {a.platform_ach_id: a for a in wows.achievements}
    assert list(by_name) == ["First Storm", "Second Wind"]
    assert by_name["First Storm"].name == "First Storm"
    assert by_name["First Storm"].description == "Win a battle"
    assert by_name["First Storm"].icon_url == "https://cdn.example/wows/1.png"
    assert by_name["First Storm"].unlocked is True
    assert by_name["Second Wind"].icon_url == "https://cdn.example/wows/2.png"
    assert by_name["Second Wind"].unlocked is False

    assert sink == {"games_seen": 2, "achievements_synced": 5}
    # numeric nickname short-circuits account search; region "eu" hosts; app id
    # and language ride on every request; account_id is the numeric nickname.
    paths = [path for _, path, _ in calls]
    assert paths == [
        "/wot/encyclopedia/achievements/",
        "/wot/account/achievements/",
        "/wows/encyclopedia/achievements/",
        "/wows/account/achievements/",
    ]
    assert [host for host, _, _ in calls] == [
        "api.worldoftanks.eu",
        "api.worldoftanks.eu",
        "api.worldofwarships.eu",
        "api.worldofwarships.eu",
    ]
    assert all(p["application_id"] == "appid" and p["language"] == "en" for _, _, p in calls)
    assert calls[1][2]["account_id"] == str(_NUMERIC_ID)
    assert calls[3][2]["account_id"] == str(_NUMERIC_ID)


async def test_fetch_searches_non_numeric_nickname_per_game(monkeypatch):
    handler, calls = _routes(wot_id=111, wows_id=222)
    _patch_http(monkeypatch, handler)
    account = {**_ACCOUNT, "external_id": "Tanker"}

    result = await WargamingPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert [g.platform_app_id for g in result.games] == ["wot", "wows"]
    search_calls = [(path, params) for _, path, params in calls if "account" in path and "achievements" not in path]
    assert [path for path, _ in search_calls] == ["/wot/account/list/", "/wows/account/search/"]
    assert all(params == {"application_id": "appid", "search": "Tanker", "type": "exact"}
               for _, params in search_calls)
    ach_params = {
        path: params for _, path, params in calls if path.endswith("/account/achievements/")
    }
    assert ach_params["/wot/account/achievements/"]["account_id"] == "111"
    assert ach_params["/wows/account/achievements/"]["account_id"] == "222"


async def test_fetch_skips_achievements_when_unchanged(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={
        "wot": {"earned": 2, "stored": 3},
        "wows": {"earned": 1, "stored": 2},
    })
    sink = {}

    result = await WargamingPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    assert [g.platform_app_id for g in result.games] == ["wot", "wows"]
    assert all(g.achievements == [] for g in result.games)  # empty = leave stored rows alone
    assert sink == {"games_seen": 2}  # achievements_synced must NOT tick on a skip
    # encyclopedia + account achievements still run, but no extra rounds
    assert len(calls) == 4


async def test_fetch_resyncs_game_when_earned_count_changed(monkeypatch):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={
        "wot": {"earned": 1, "stored": 3},  # earned moved 1 -> 2
        "wows": {"earned": 1, "stored": 2},
    })
    sink = {}

    result = await WargamingPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    wot, wows = result.games
    assert len(wot.achievements) == 3
    assert wows.achievements == []
    assert sink == {"games_seen": 2, "achievements_synced": 3}


async def test_fetch_resyncs_game_when_stored_below_total(monkeypatch):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={
        "wot": {"earned": 2, "stored": 2},  # encyclopedia grew: stored < total
        "wows": {"earned": 1, "stored": 2},
    })

    result = await WargamingPlatform().fetch(_ACCOUNT, known, ProgressReporter({}))

    wot, wows = result.games
    assert len(wot.achievements) == 3
    assert wows.achievements == []


@pytest.mark.parametrize("body", [{"data": {}}, {"data": {str(_NUMERIC_ID): None}}])
async def test_fetch_marks_no_data_game_removed(monkeypatch, body):
    handler, _ = _routes(overrides={"/wows/account/achievements/": (200, body)})
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await WargamingPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert result.removed_platform_app_ids == ["wows"]
    assert [g.platform_app_id for g in result.games] == ["wot"]
    assert sink == {"games_seen": 1, "achievements_synced": 3}


async def test_fetch_continues_other_game_when_search_fails(monkeypatch):
    handler, calls = _routes(
        overrides={"/wot/account/list/": (500, {"data": []})},
        wows_id=222,
    )
    _patch_http(monkeypatch, handler)
    account = {**_ACCOUNT, "external_id": "Tanker"}

    result = await WargamingPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert [g.platform_app_id for g in result.games] == ["wows"]
    paths = [path for _, path, _ in calls]
    assert "/wot/encyclopedia/achievements/" not in paths


async def test_fetch_continues_other_game_when_search_is_empty(monkeypatch):
    handler, calls = _routes(
        overrides={"/wows/account/search/": {"data": []}},
        wot_id=111,  # wot search default returns 111
    )
    _patch_http(monkeypatch, handler)
    account = {**_ACCOUNT, "external_id": "Tanker"}

    result = await WargamingPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert [g.platform_app_id for g in result.games] == ["wot"]
    paths = [path for _, path, _ in calls]
    assert "/wows/encyclopedia/achievements/" not in paths


async def test_fetch_skips_game_when_achievements_request_fails(monkeypatch):
    handler, _ = _routes(overrides={"/wot/account/achievements/": (500, {})})
    _patch_http(monkeypatch, handler)

    result = await WargamingPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert [g.platform_app_id for g in result.games] == ["wows"]
    assert result.removed_platform_app_ids == []


@pytest.mark.parametrize("enc_route", [
    (200, {"data": {}}),
    (500, {}),
])
async def test_fetch_falls_back_to_account_achievements_when_encyclopedia_empty(monkeypatch, enc_route):
    handler, _ = _routes(overrides={"/wot/encyclopedia/achievements/": enc_route})
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await WargamingPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    wot = result.games[0]
    assert wot.platform_app_id == "wot"
    assert wot.total_achievements == 3  # raw_achievements keys
    assert wot.earned == 2
    assert [a.platform_ach_id for a in wot.achievements] == ["ach_first", "ach_ace", "ach_plain"]
    assert all(a.name == a.platform_ach_id and a.icon_url is None for a in wot.achievements)
    assert [a.unlocked for a in wot.achievements] == [True, True, False]
    assert sink == {"games_seen": 2, "achievements_synced": 5}


async def test_fetch_raises_when_unconfigured(monkeypatch):
    monkeypatch.setattr(config, "WARGAMING_APP_ID", "")
    monkeypatch.setattr(config, "WARGAMING_NICKNAME", "")
    account = {"user_id": 1, "external_id": "", "credentials": {}}

    with pytest.raises(RuntimeError, match="Wargaming not configured"):
        await WargamingPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))


async def test_external_id_for_falls_back_to_config_nickname(monkeypatch):
    monkeypatch.setattr(config, "WARGAMING_NICKNAME", "FallbackNick")
    platform = WargamingPlatform()

    assert await platform.external_id_for({"external_id": "FromForm"}) == "FromForm"
    assert await platform.external_id_for({"external_id": ""}) == "FallbackNick"


@requires_db
async def test_run_platform_sync_persists_rows_and_removes_games(monkeypatch, db_conn):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "wgtester", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}

    platform = WargamingPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn,
        "SELECT la.id, la.external_id FROM linked_accounts la WHERE la.platform = 'wargaming'",
    )
    assert linked, "linked account row missing"
    assert linked["external_id"] == str(_NUMERIC_ID)

    wot_pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'wargaming' AND platform_app_id = 'wot'",
    )
    assert wot_pg["name"] == "World of Tanks"
    assert wot_pg["total_achievements"] == 3
    wows_pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'wargaming' AND platform_app_id = 'wows'",
    )
    assert wows_pg["name"] == "World of Warships"
    assert wows_pg["total_achievements"] == 2

    wot_ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", wot_pg["id"])
    assert wot_ug["linked_account_id"] == linked["id"]
    assert wot_ug["earned_achievements"] == 2
    assert wot_ug["total_achievements"] == 3
    wows_ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", wows_pg["id"])
    assert wows_ug["earned_achievements"] == 1
    assert wows_ug["total_achievements"] == 2

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, a.name, a.icon_url, ua.unlocked FROM achievements a "
        "JOIN user_achievements ua ON ua.achievement_id = a.id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        wot_pg["id"],
    )
    assert [(r["platform_ach_id"], r["unlocked"]) for r in rows] == [
        ("ach_ace", True), ("ach_first", True), ("ach_plain", False),
    ]
    assert rows[0]["icon_url"] == "https://cdn.example/wot/2.png"
    assert rows[1]["icon_url"] == "https://cdn.example/wot/1.png"
    assert rows[2]["icon_url"] is None

    wows_rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, a.name, ua.unlocked FROM achievements a "
        "JOIN user_achievements ua ON ua.achievement_id = a.id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        wows_pg["id"],
    )
    assert [(r["platform_ach_id"], r["unlocked"]) for r in wows_rows] == [
        ("First Storm", True), ("Second Wind", False),
    ]
    assert progress == {"games_seen": 2, "achievements_synced": 5}

    # Second sync: wows has no data -> its user_games row is deleted, wot stays.
    handler2, _ = _routes(overrides={"/wows/account/achievements/": (200, {"data": {}})})
    _patch_http(monkeypatch, handler2)
    second = WargamingPlatform()
    second_progress = {}
    await run_platform_sync(second, account, db_conn, second_progress)

    remaining = await fetch(
        db_conn,
        "SELECT pg.platform_app_id FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s ORDER BY pg.platform_app_id",
        linked["id"],
    )
    assert [r["platform_app_id"] for r in remaining] == ["wot"]
    # wot was skipped (earned unchanged), so only its game tick is recorded
    assert second_progress == {"games_seen": 1}
