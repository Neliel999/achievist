"""
Tests for app/platforms/psn.py. A PSN sync stitches together several
endpoints — earned status, trophy details and play time each come from a
different one — so these stub them all with httpx.MockTransport and run
without real network access or a PSN sign-in.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app.db import fetch, fetchrow
from app.db.repositories.accounts import upsert_linked_account
from app.db.repositories.achievements import upsert_achievement
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.db.repositories.users import create_user
from app.platforms import psn
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.psn import PSNPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

ACCOUNT = "4242"
GAME = "NPWR00001_00"
GAME_2 = "NPWR00002_00"

_PSN_ACCOUNT = {"user_id": 1, "external_id": "someone", "credentials": {}}

TROPHY_TITLE = {
    "npCommunicationId": GAME,
    "trophyTitleName": "Cool Game",
    "trophyTitleIconUrl": "https://icon/game.png",
    "trophyTitlePlatform": "PS4",
    "definedTrophies": {"bronze": 1, "silver": 1, "gold": 0, "platinum": 0},
    "earnedTrophies": {"bronze": 1, "silver": 0, "gold": 0, "platinum": 0},
}

TROPHY_TITLE_2 = {
    "npCommunicationId": GAME_2,
    "trophyTitleName": "Second Game",
    "trophyTitleIconUrl": "https://icon/game2.png",
    "trophyTitlePlatform": "PS5",
    "definedTrophies": {"bronze": 1, "silver": 1, "gold": 0, "platinum": 0},
    "earnedTrophies": {"bronze": 1, "silver": 0, "gold": 0, "platinum": 0},
}

# The per-user endpoint: earned status only, no name/description/icon.
EARNED = [
    {"trophyId": 0, "trophyType": "bronze", "earned": True,
     "earnedDateTime": "2026-10-01T12:00:00Z", "trophyEarnedRate": "55.5"},
    {"trophyId": 1, "trophyType": "silver", "earned": False, "trophyEarnedRate": "10.1"},
]

# The game's own trophy list.
DETAILS = [
    {"trophyId": 0, "trophyType": "bronze", "trophyName": "First Steps",
     "trophyDetail": "Finish the tutorial", "trophyIconUrl": "https://icon/0.png"},
    {"trophyId": 1, "trophyType": "silver", "trophyName": "Seasoned",
     "trophyDetail": "Beat the game on Hard", "trophyIconUrl": "https://icon/1.png"},
]

# Two regional releases of GAME, a collection spanning two trophy sets, and a
# title PSN doesn't recognise (which fails any lookup batch it's part of).
PLAYED = [
    {"titleId": "CUSA00001_00", "playDuration": "PT12H30M15S", "lastPlayedDateTime": "2026-10-20T18:00:00Z"},
    {"titleId": "CUSA00002_00", "playDuration": "PT1H5M", "lastPlayedDateTime": "2026-10-25T21:15:30.12Z"},
    {"titleId": "CUSA00003_00", "playDuration": "PT40H", "lastPlayedDateTime": "2026-09-01T10:00:00Z"},
    {"titleId": "CUSA00004_00", "playDuration": "PT2H", "lastPlayedDateTime": "2026-08-01T10:00:00Z"},
]
TROPHY_SETS = {
    "CUSA00001_00": [GAME],
    "CUSA00002_00": [GAME],
    "CUSA00003_00": ["NPWR00010_00", "NPWR00011_00"],
}


def _handler(game_list_status: int = 200, profile_status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/search/v1/universalSearch":
            return httpx.Response(200, json={"domainResponses": [{"results": [
                {"socialMetadata": {"onlineId": "someone_else", "accountId": "999"}},
                {"socialMetadata": {"onlineId": "Someone", "accountId": ACCOUNT}},
            ]}]})
        if path == "/userProfile/v1/users/someone/profile2":
            if profile_status != 200:
                return httpx.Response(profile_status, text="<HTML>Access Denied</HTML>")
            return httpx.Response(200, json={"profile": {"accountId": ACCOUNT}})
        if path == f"/api/trophy/v1/users/{ACCOUNT}/trophyTitles":
            return httpx.Response(200, json={"trophyTitles": [TROPHY_TITLE], "totalItemCount": 1})
        if path == f"/api/trophy/v1/users/{ACCOUNT}/npCommunicationIds/{GAME}/trophyGroups/all/trophies":
            return httpx.Response(200, json={"trophies": EARNED})
        if path == f"/api/trophy/v1/npCommunicationIds/{GAME}/trophyGroups/all/trophies":
            return httpx.Response(200, json={"trophies": DETAILS})
        if path == f"/api/gamelist/v2/users/{ACCOUNT}/titles":
            if game_list_status != 200:
                return httpx.Response(game_list_status, json={"error": {"message": "Forbidden"}})
            return httpx.Response(200, json={"titles": PLAYED, "totalItemCount": len(PLAYED)})
        if path == f"/api/trophy/v1/users/{ACCOUNT}/titles/trophyTitles":
            ids = request.url.params["npTitleIds"].split(",")
            assert len(ids) <= 5
            if any(i not in TROPHY_SETS for i in ids):
                return httpx.Response(404, json={"error": {"message": "Resource not found"}})
            return httpx.Response(200, json={"titles": [
                {"npTitleId": i, "trophyTitles": [{"npCommunicationId": s} for s in TROPHY_SETS[i]]}
                for i in ids
            ]})
        raise AssertionError(f"unexpected request: {request.url}")
    return handler


@pytest.fixture
def psn_api(monkeypatch):
    """Route the PSN sync to a stub API: call the returned function with a handler."""
    async def fake_token():
        return "token"

    monkeypatch.setattr(psn, "get_access_token", fake_token)
    monkeypatch.setattr(psn.config, "REQUEST_DELAY_SECONDS", 0)
    psn._trophy_sets_by_title.clear()

    def install(handler):
        monkeypatch.setattr(
            psn, "make_client",
            lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        )

    yield install
    psn._trophy_sets_by_title.clear()


async def _fetch(psn_api, handler, known=None, sink=None):
    psn_api(handler)
    sink = {} if sink is None else sink
    result = await PSNPlatform().fetch(
        _PSN_ACCOUNT, known or KnownSyncState(), ProgressReporter(sink),
    )
    return result, sink


async def _sync(conn) -> int:
    user = await create_user(conn, "parent", "x")
    await run_platform_sync(PSNPlatform(), {"external_id": "someone", "user_id": user["id"]}, conn)
    await conn.commit()
    return await upsert_linked_account(conn, user["id"], "psn", "someone")


async def _user_game(conn, linked_id: int) -> dict:
    return await fetchrow(
        conn,
        "SELECT ug.playtime_minutes, ug.last_played_at, ug.earned_achievements FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s AND pg.platform_app_id = %s",
        linked_id, GAME,
    )


async def _trophies(conn) -> list[dict]:
    return await fetch(
        conn,
        "SELECT a.name, a.description, a.icon_url FROM achievements a "
        "JOIN platform_games pg ON pg.id = a.platform_game_id "
        "WHERE pg.platform_app_id = %s ORDER BY a.platform_ach_id",
        GAME,
    )


def test_play_minutes_parses_psn_durations():
    assert psn._play_minutes("PT228H56M33S") == 228 * 60 + 56
    assert psn._play_minutes("PT45M") == 45
    assert psn._play_minutes("PT3H") == 180
    assert psn._play_minutes("PT0S") == 0
    assert psn._play_minutes(None) == 0
    assert psn._play_minutes("garbage") == 0


async def test_fetch_paginates_trophy_titles(psn_api):
    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        path = request.url.path
        calls.append((path, params))
        if path == "/userProfile/v1/users/someone/profile2":
            return httpx.Response(200, json={"profile": {"accountId": ACCOUNT}})
        if path == f"/api/trophy/v1/users/{ACCOUNT}/trophyTitles":
            offset = int(params["offset"])
            page = [TROPHY_TITLE, TROPHY_TITLE_2][offset:offset + 1]
            return httpx.Response(200, json={"trophyTitles": page, "totalItemCount": 2})
        if path == f"/api/gamelist/v2/users/{ACCOUNT}/titles":
            return httpx.Response(200, json={"titles": [], "totalItemCount": 0})
        if path in (
            f"/api/trophy/v1/users/{ACCOUNT}/npCommunicationIds/{GAME}/trophyGroups/all/trophies",
            f"/api/trophy/v1/users/{ACCOUNT}/npCommunicationIds/{GAME_2}/trophyGroups/all/trophies",
        ):
            return httpx.Response(200, json={"trophies": EARNED})
        if path in (
            f"/api/trophy/v1/npCommunicationIds/{GAME}/trophyGroups/all/trophies",
            f"/api/trophy/v1/npCommunicationIds/{GAME_2}/trophyGroups/all/trophies",
        ):
            return httpx.Response(200, json={"trophies": DETAILS})
        raise AssertionError(f"unexpected request: {request.url}")

    result, sink = await _fetch(psn_api, handler)

    assert [g.platform_app_id for g in result.games] == [GAME, GAME_2]
    assert [g.name for g in result.games] == ["Cool Game", "Second Game"]
    assert [g.psn_console for g in result.games] == ["PS4", "PS5"]
    assert [len(g.achievements) for g in result.games] == [2, 2]
    offsets = [
        int(params["offset"]) for path, params in calls
        if path == f"/api/trophy/v1/users/{ACCOUNT}/trophyTitles"
    ]
    assert offsets == [0, 1]
    services = {
        params["npServiceName"] for path, params in calls
        if "/npCommunicationIds/" in path and "fields" in params
    }
    assert services == {"trophy", "trophy2"}
    assert sink == {"games_seen": 2, "achievements_synced": 4}


async def test_fetch_maps_playtime_from_game_list(psn_api):
    result, _ = await _fetch(psn_api, _handler())

    game = result.games[0]
    # Both regional releases count; the collection and the unrecognised title don't.
    assert game.playtime_minutes == (12 * 60 + 30) + 65
    assert game.last_played_at == datetime(2026, 10, 25, 21, 15, 30, 120000, tzinfo=timezone.utc)
    assert psn._trophy_sets_by_title == {
        "CUSA00001_00": [GAME],
        "CUSA00002_00": [GAME],
        "CUSA00003_00": ["NPWR00010_00", "NPWR00011_00"],
    }


async def test_fetch_skips_unchanged_trophies(psn_api):
    calls = []
    base = _handler()

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return base(request)

    known = KnownSyncState(earned_counts={GAME: {"earned": 1, "stored": 2}})
    result, sink = await _fetch(psn_api, handler, known=known)

    game = result.games[0]
    assert game.total_achievements == 2
    assert game.earned == 1
    assert game.achievements == []  # empty = "leave stored achievements alone"
    assert not [p for p in calls if f"/npCommunicationIds/{GAME}/" in p]
    assert sink == {"games_seen": 1}  # achievements_synced must NOT tick on a skip


@pytest.mark.parametrize("cached", [
    {"earned": 0, "stored": 2},  # earned changed
    {"earned": 1, "stored": 1},  # stored below total
    {"earned": 1, "stored": 0},  # never stored details
])
async def test_fetch_resyncs_when_cached_counts_dont_match(psn_api, cached):
    known = KnownSyncState(earned_counts={GAME: cached})
    result, sink = await _fetch(psn_api, _handler(), known=known)

    assert len(result.games[0].achievements) == 2
    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_missing_details_override_is_not_skipped(psn_api):
    calls = []
    base = _handler()

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return base(request)

    known = KnownSyncState(
        earned_counts={GAME: {"earned": 1, "stored": 2}},
        psn_games_missing_trophy_details={GAME},
    )
    result, sink = await _fetch(psn_api, handler, known=known)

    assert [a.name for a in result.games[0].achievements] == ["First Steps", "Seasoned"]
    assert f"/api/trophy/v1/users/{ACCOUNT}/npCommunicationIds/{GAME}/trophyGroups/all/trophies" in calls
    assert f"/api/trophy/v1/npCommunicationIds/{GAME}/trophyGroups/all/trophies" in calls
    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_maps_trophies_and_console(psn_api):
    result, sink = await _fetch(psn_api, _handler())

    game = result.games[0]
    assert game.platform_app_id == GAME
    assert game.name == "Cool Game"
    assert game.icon_url == "https://icon/game.png"
    assert game.total_achievements == 2
    assert game.earned == 1
    assert game.psn_console == "PS4"
    assert [(a.platform_ach_id, a.name, a.description, a.icon_url, a.points,
             a.rarity_pct, a.unlocked, a.unlocked_at) for a in game.achievements] == [
        ("0", "First Steps", "Finish the tutorial", "https://icon/0.png", 15,
         55.5, True, datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)),
        ("1", "Seasoned", "Beat the game on Hard", "https://icon/1.png", 30,
         10.1, False, None),
    ]
    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_keeps_placeholder_names_when_details_fail(psn_api):
    base = _handler()

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/trophy/v1/npCommunicationIds/{GAME}/trophyGroups/all/trophies":
            return httpx.Response(500, json={"error": "boom"})
        return base(request)

    result, sink = await _fetch(psn_api, handler)

    achievements = result.games[0].achievements
    assert [(a.platform_ach_id, a.name, a.description, a.icon_url) for a in achievements] == [
        ("0", "Trophy 0", None, None),
        ("1", "Trophy 1", None, None),
    ]
    assert [a.points for a in achievements] == [15, 30]
    assert [a.unlocked for a in achievements] == [True, False]
    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_raises_when_trophies_are_private(psn_api):
    base = _handler()

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/trophy/v1/users/{ACCOUNT}/trophyTitles":
            return httpx.Response(403, json={"error": {"message": "Forbidden"}})
        return base(request)

    with pytest.raises(RuntimeError, match="PlayStation profile 'someone' has trophies set to private"):
        await _fetch(psn_api, handler)


@requires_db
async def test_sync_stores_trophy_details_and_play_time(psn_api, db_conn):
    psn_api(_handler())

    linked_id = await _sync(db_conn)

    assert [(t["name"], t["description"], t["icon_url"]) for t in await _trophies(db_conn)] == [
        ("First Steps", "Finish the tutorial", "https://icon/0.png"),
        ("Seasoned", "Beat the game on Hard", "https://icon/1.png"),
    ]
    unlocks = await fetch(
        db_conn,
        "SELECT ua.unlocked, ua.unlocked_at FROM user_achievements ua "
        "JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE ua.linked_account_id = %s ORDER BY a.platform_ach_id",
        linked_id,
    )
    assert [(u["unlocked"], u["unlocked_at"]) for u in unlocks] == [
        (True, datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)),
        (False, None),
    ]
    game = await _user_game(db_conn, linked_id)
    # Both regional releases count; the collection and the unrecognised title don't.
    assert game["playtime_minutes"] == (12 * 60 + 30) + 65
    assert game["last_played_at"] == datetime(2026, 10, 25, 21, 15, 30, 120000, tzinfo=timezone.utc)
    console = await fetchrow(
        db_conn,
        "SELECT pg.psn_console FROM platform_games pg WHERE pg.platform_app_id = %s",
        GAME,
    )
    assert console["psn_console"] == "PS4"


@requires_db
async def test_sync_repairs_trophies_stored_without_details(psn_api, db_conn):
    """Placeholder-named trophies get fixed even when nothing new was earned since."""
    psn_api(_handler())
    user = await create_user(db_conn, "parent", "x")
    linked_id = await upsert_linked_account(db_conn, user["id"], "psn", "someone")
    pg_id = await upsert_platform_game(db_conn, "psn", GAME, "Cool Game", None, 2)
    await upsert_user_game(db_conn, linked_id, pg_id, 0, 1, 2)
    for trophy_id in ("0", "1"):
        await upsert_achievement(db_conn, pg_id, trophy_id, f"Trophy {trophy_id}", None, None, 15, None)

    await run_platform_sync(PSNPlatform(), {"external_id": "someone", "user_id": user["id"]}, db_conn)

    assert [t["name"] for t in await _trophies(db_conn)] == ["First Steps", "Seasoned"]


@requires_db
async def test_sync_without_game_list_still_imports_trophies(psn_api, db_conn):
    psn_api(_handler(game_list_status=403))

    linked_id = await _sync(db_conn)

    game = await _user_game(db_conn, linked_id)
    assert game["playtime_minutes"] == 0
    assert game["earned_achievements"] == 1
    assert [t["name"] for t in await _trophies(db_conn)] == ["First Steps", "Seasoned"]


@requires_db
async def test_sync_finds_account_by_search_when_profile_lookup_is_refused(psn_api, db_conn):
    psn_api(_handler(profile_status=403))

    linked_id = await _sync(db_conn)

    assert [t["name"] for t in await _trophies(db_conn)] == ["First Steps", "Seasoned"]
    assert (await _user_game(db_conn, linked_id))["earned_achievements"] == 1


@requires_db
async def test_run_platform_sync_persists_sync_result(psn_api, db_conn):
    psn_api(_handler())
    user = await create_user(db_conn, "adapter", "x")
    account = {"user_id": user["id"], "external_id": "someone", "credentials": {}}
    platform = PSNPlatform()
    progress = {}

    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn, "SELECT id, external_id FROM linked_accounts WHERE platform = 'psn'",
    )
    assert linked["external_id"] == "someone"
    pg = await fetchrow(
        db_conn,
        "SELECT id, name, psn_console, total_achievements FROM platform_games "
        "WHERE platform = 'psn' AND platform_app_id = %s",
        GAME,
    )
    assert pg["name"] == "Cool Game"
    assert pg["psn_console"] == "PS4"
    assert pg["total_achievements"] == 2
    ug = await fetchrow(
        db_conn,
        "SELECT earned_achievements, total_achievements, playtime_minutes FROM user_games "
        "WHERE linked_account_id = %s AND platform_game_id = %s",
        linked["id"], pg["id"],
    )
    assert ug["earned_achievements"] == 1
    assert ug["total_achievements"] == 2
    assert ug["playtime_minutes"] == (12 * 60 + 30) + 65
    achievements = await fetch(
        db_conn,
        "SELECT platform_ach_id, name, points FROM achievements "
        "WHERE platform_game_id = %s ORDER BY platform_ach_id",
        pg["id"],
    )
    assert [(a["platform_ach_id"], a["name"], a["points"]) for a in achievements] == [
        ("0", "First Steps", 15),
        ("1", "Seasoned", 30),
    ]
    unlocks = await fetch(
        db_conn,
        "SELECT ua.unlocked FROM user_achievements ua "
        "JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE ua.linked_account_id = %s ORDER BY a.platform_ach_id",
        linked["id"],
    )
    assert [u["unlocked"] for u in unlocks] == [True, False]
    assert progress == {"games_seen": 1, "achievements_synced": 2}


def test_normalize_console():
    assert psn._normalize_console("PS5") == "PS5"
    assert psn._normalize_console("PS3,PSVITA") == "PS3,PSVITA"
    assert psn._normalize_console("psvita") == "PSVITA"
    assert psn._normalize_console("PS4, PS4") == "PS4"
    # PSPC is PSN's token for a PC-shared trophy list (PS5+PC cross-buy)
    assert psn._normalize_console("PS5,PSPC") == "PS5,PC"
    assert psn._normalize_console("") is None
    assert psn._normalize_console(None) is None
