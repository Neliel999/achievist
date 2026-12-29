"""Tests for the Guild Wars 2 platform's fetch() contract (issue #102).

Same shape as tests/test_retroachievements.py: the platform module is DB-free,
fetch() takes the account, the earned-count snapshot from last sync ("known")
and a progress reporter, and returns a SyncResult. HTTP is injected by
replacing the module's make_client with one built on httpx.MockTransport —
recorded request/response shapes only, no network, no database. The last
test exercises run_platform_sync against a real database.
"""

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.platforms import guildwars2 as gw2
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.guildwars2 import GuildWars2Platform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {
    "user_id": 1,
    "external_id": "gw2",
    "credentials": {"api_key": "sekrit"},
}

_ALL_IDS = [1, 2, 3, 4]  # the full achievement catalog -> total = 4

_ACCOUNT_ACHIEVEMENTS = [
    {"id": 1, "done": True},
    {"id": 2, "done": False, "current": 5, "max": 10},  # progressed, not done
    {"id": 3, "done": True},
]

_DETAILS = [
    {"id": 1, "name": "Fireworks", "requirement": "Watch fireworks", "icon": "https://render/1.png"},
    {"id": 2, "name": "Climber", "description": "Climb the mountain", "icon": None},
    {"id": 3, "name": "Veteran", "requirement": None, "description": "Kill veterans"},
]


def _patch_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        gw2, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _routes(calls=None, detail=_DETAILS, detail_status=200):
    """A handler serving the three GW2 endpoints, recording every request."""
    if calls is None:
        calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append((request.url.path, params))
        if "account" in request.url.path:
            return httpx.Response(200, json=_ACCOUNT_ACHIEVEMENTS)
        if "ids" in params:  # the detail batch call
            if detail_status != 200:
                return httpx.Response(detail_status, json=[])
            wanted = {int(x) for x in params["ids"].split(",")}
            return httpx.Response(200, json=[d for d in detail if d["id"] in wanted])
        return httpx.Response(200, json=_ALL_IDS)

    return handler, calls


async def test_fetch_maps_the_single_game_and_achievements(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await GuildWars2Platform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert len(result.games) == 1
    game = result.games[0]
    assert game.platform_app_id == "gw2"
    assert game.name == "Guild Wars 2"
    assert game.total_achievements == 4
    assert game.earned == 2

    assert len(game.achievements) == 3
    by_id = {a.platform_ach_id: a for a in game.achievements}
    assert by_id["1"].name == "Fireworks"
    assert by_id["1"].description == "Watch fireworks"  # requirement preferred
    assert by_id["1"].icon_url == "https://render/1.png"
    assert by_id["1"].unlocked is True
    assert by_id["2"].description == "Climb the mountain"  # description fallback
    assert by_id["2"].unlocked is False
    assert by_id["3"].name == "Veteran"
    assert by_id["3"].description == "Kill veterans"  # requirement None -> description
    assert by_id["3"].icon_url is None

    assert sink == {"games_seen": 1, "achievements_synced": 3}


async def test_fetch_sends_bearer_token_on_every_request(monkeypatch):
    handler, calls = _routes()
    seen_headers = []

    async def recording_handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("Authorization"))
        return await handler(request)

    _patch_http(monkeypatch, recording_handler)
    await GuildWars2Platform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert seen_headers and all(h == "Bearer sekrit" for h in seen_headers)
    # three endpoint shapes were hit: catalog, account progress, detail batch
    paths = [p for p, _ in calls]
    assert paths == ["/v2/achievements", "/v2/account/achievements", "/v2/achievements"]


async def test_fetch_skips_details_when_nothing_changed(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"gw2": {"earned": 2, "stored": 4}})
    sink = {}

    result = await GuildWars2Platform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    # catalog + account progress only — no detail batch round-trip
    paths = [p for p, params in calls if "ids" not in params]
    assert paths == ["/v2/achievements", "/v2/account/achievements"]
    assert result.games[0].achievements == []  # empty = "leave stored achievements alone"
    assert sink == {"games_seen": 1}  # achievements_synced must NOT tick on a skip


async def test_fetch_resyncs_when_earned_grew(monkeypatch):
    # stored >= earned > 0 was true last time, but earned moved 2 -> 3:
    # the skip must not fire, details are fetched again.
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"gw2": {"earned": 1, "stored": 4}})

    result = await GuildWars2Platform().fetch(_ACCOUNT, known, ProgressReporter({}))

    assert len(result.games[0].achievements) == 3
    assert any("ids" in params for _, params in calls)


async def test_fetch_raises_when_unconfigured(monkeypatch):
    from app.platforms.guildwars2 import GuildWars2Platform as P
    account = {"user_id": 1, "external_id": "gw2", "credentials": {}}
    monkeypatch.setattr(config, "GW2_API_KEY", "")
    with pytest.raises(RuntimeError, match="GW2_API_KEY"):
        await P().fetch(account, KnownSyncState(), ProgressReporter({}))


@requires_db
async def test_run_platform_sync_persists_sync_result(monkeypatch, db_conn):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "gw2tester", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}

    platform = GuildWars2Platform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn, "SELECT la.id FROM linked_accounts la WHERE la.platform = 'guildwars2'",
    )
    assert linked, "linked account row missing"

    pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'guildwars2' AND platform_app_id = 'gw2'",
    )
    assert pg["total_achievements"] == 4

    ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", pg["id"])
    assert ug["linked_account_id"] == linked["id"]
    assert ug["earned_achievements"] == 2
    assert ug["total_achievements"] == 4

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, ua.unlocked FROM achievements a "
        "JOIN user_achievements ua ON ua.achievement_id = a.id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        pg["id"],
    )
    assert [(r["platform_ach_id"], r["unlocked"]) for r in rows] == [
        ("1", True), ("2", False), ("3", True),
    ]
    assert progress == {"games_seen": 1, "achievements_synced": 3}
