"""Tests for the Xbox platform's fetch() contract (issue #102).

The platform module is DB-free since the #102 migration: fetch() takes the
account, the earned-count snapshot from last sync ("known") and a progress
reporter, and returns a SyncResult. HTTP is injected by replacing the
module's make_client with one built on httpx.MockTransport — recorded
request/response shapes only, no network and no database. The last test
exercises run_platform_sync against a real database.
"""

import logging
from datetime import datetime, timezone

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.platforms import xbox as xbox_mod
from app.platforms import xbox_auth
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.xbox import XboxPlatform
from app.platforms.xbox_auth import XboxTokens
from app.sync import run_platform_sync
from tests.conftest import requires_db

SIGNED_IN_XUID = "1111111111111111"
OWNER_XUID = "2222222222222222"

ACCOUNT = {"user_id": 1, "external_id": "xbox", "credentials": {}}

MODERN_TITLE_ID = "1001"
LEGACY_TITLE_ID = "1002"

MODERN_TITLE = {
    "titleId": MODERN_TITLE_ID,
    "name": "Modern Adventure",
    "achievement": {
        "totalAchievements": 2,
        "currentAchievements": 1,
        "totalGamerscore": 100,
        "sourceVersion": 2,
    },
    "titleHistory": {"lastTimePlayed": "2024-05-06T07:08:09Z", "minutesPlayed": 90},
    "images": [{"type": "Icon", "url": "https://img/modern-icon.png"}],
    "pfn": "PFN-MODERN",
    "storeId": "STORE-MODERN",
}

LEGACY_TITLE = {
    "titleId": LEGACY_TITLE_ID,
    "name": "Retro Adventure",
    "achievement": {
        "totalAchievements": 2,
        "currentAchievements": 2,
        "totalGamerscore": 50,
        "sourceVersion": 1,
    },
    "titleHistory": {"lastTimePlayed": "2024-01-01T00:00:00Z", "minutesPlayed": 30},
    "images": [],
    "pfn": None,
    "storeId": None,
    "displayImage": "https://img/legacy-tile.png",
}

MODERN_ACH = {
    "achievements": [
        {
            "id": "m1",
            "name": "First Step",
            "description": "Do a thing",
            "progressState": "Achieved",
            "progression": {"timeUnlocked": "2024-05-06T00:00:00Z"},
            "mediaAssets": [{"type": "Icon", "url": "https://img/m1.png"}],
            "rewards": [{"type": "Gamerscore", "value": "25"}],
            "rarity": {"currentPercentage": "12.5"},
        },
        {
            "id": "m2",
            "name": "Second Step",
            "lockedDescription": "Locked desc",
            "progressState": "InProgress",
            "mediaAssets": [{"type": "Icon", "url": "https://img/m2.png"}],
            "rewards": [{"type": "Gamerscore", "value": "10"}],
        },
    ],
}

LEGACY_ACH = {
    "achievements": [
        {
            "id": "l1",
            "name": "Old Unlock",
            "description": "Old desc",
            "gamerscore": 20,
            "imageId": 36,
            "timeUnlocked": "2024-02-01T00:00:00Z",
        },
        {
            "id": "l2",
            "name": "Placeholder Date",
            "gamerscore": 5,
            "imageId": 2,
            "timeUnlocked": "1753-01-01T00:00:00Z",
        },
    ],
    "pagingInfo": {},
}


def _patch_http(monkeypatch, handler, xuid=SIGNED_IN_XUID):
    """Route outbound HTTP through a MockTransport, zero delay, stub tokens."""
    monkeypatch.setattr(
        xbox_mod, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "stub-refresh-token")

    token_calls = []

    async def fake_get_tokens(refresh_token):
        token_calls.append(refresh_token)
        return XboxTokens(xsts_token="stub-xsts-token", user_hash="stub-user-hash", xuid=xuid)

    monkeypatch.setattr(xbox_auth, "get_tokens", fake_get_tokens)
    return token_calls


def _routes(titles=None, modern_ach=None, legacy_ach=None,
            modern_status=200, legacy_status=200):
    """A handler serving titleHistory plus the v2/v1 achievements endpoints."""
    titles = [MODERN_TITLE, LEGACY_TITLE] if titles is None else titles
    modern_ach = MODERN_ACH if modern_ach is None else modern_ach
    legacy_ach = LEGACY_ACH if legacy_ach is None else legacy_ach
    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = dict(request.url.params)
        calls.append({
            "url": str(request.url),
            "path": path,
            "params": params,
            "contract": request.headers.get("x-xbl-contract-version"),
            "auth": request.headers.get("authorization"),
        })
        if "titleHistory" in path:
            return httpx.Response(200, json={"titles": titles})
        if path.endswith("/achievements"):
            if params.get("titleId") == LEGACY_TITLE_ID:
                if legacy_status != 200:
                    return httpx.Response(legacy_status, json={})
                return httpx.Response(200, json=legacy_ach)
            if modern_status != 200:
                return httpx.Response(modern_status, json={})
            return httpx.Response(200, json=modern_ach)
        raise AssertionError(f"unexpected request: {request.url}")

    return handler, calls


async def test_fetch_maps_games_achievements_and_platform_columns(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert [g.platform_app_id for g in result.games] == [MODERN_TITLE_ID, LEGACY_TITLE_ID]
    modern, legacy = result.games

    assert modern.name == "Modern Adventure"
    assert modern.icon_url == "https://img/modern-icon.png"
    assert modern.total_achievements == 2
    assert modern.earned == 1
    assert modern.playtime_minutes == 90
    assert modern.last_played_at == datetime(2024, 5, 6, 7, 8, 9, tzinfo=timezone.utc)
    assert modern.store_id == "STORE-MODERN"
    assert modern.xbox_pfn == "PFN-MODERN"
    assert modern.is_360 is False

    first, second = modern.achievements
    assert first.platform_ach_id == "m1"
    assert first.name == "First Step"
    assert first.description == "Do a thing"
    assert first.icon_url == "https://img/m1.png"
    assert first.points == 25
    assert first.rarity_pct == 12.5
    assert first.unlocked is True
    assert first.unlocked_at == datetime(2024, 5, 6, 0, 0, tzinfo=timezone.utc)
    assert second.platform_ach_id == "m2"
    assert second.description == "Locked desc"
    assert second.points == 10
    assert second.rarity_pct is None
    assert second.unlocked is False
    assert second.unlocked_at is None

    assert legacy.name == "Retro Adventure"
    # No Image decoration: falls back to displayImage.
    assert legacy.icon_url == "https://img/legacy-tile.png"
    assert legacy.store_id is None
    assert legacy.xbox_pfn is None
    assert legacy.is_360 is True

    old, placeholder = legacy.achievements
    assert old.platform_ach_id == "l1"
    assert old.name == "Old Unlock"
    assert old.description == "Old desc"
    assert old.points == 20
    assert old.icon_url == (
        f"https://image-ssl.xboxlive.com/global/t.{int(LEGACY_TITLE_ID):x}/ach/0/24"
    )
    assert old.unlocked is True
    assert old.unlocked_at == datetime(2024, 2, 1, tzinfo=timezone.utc)
    assert placeholder.points == 5
    assert placeholder.unlocked is True
    assert placeholder.unlocked_at is None  # 1753 placeholder filtered, still unlocked

    assert sink == {"games_seen": 2, "achievements_synced": 4}

    # Every request goes to the signed-in XUID with the XBL auth header.
    assert all(f"/users/xuid({SIGNED_IN_XUID})/" in c["url"] for c in calls)
    assert all(c["auth"] == "XBL3.0 x=stub-user-hash;stub-xsts-token" for c in calls)
    # Modern titles use contract v2; 360 titles use v1.
    ach_calls = [c for c in calls if c["path"].endswith("/achievements")]
    assert [(c["params"]["titleId"], c["contract"]) for c in ach_calls] == [
        (MODERN_TITLE_ID, "2"),
        (LEGACY_TITLE_ID, "1"),
    ]


async def test_fetch_skips_modern_title_when_earned_unchanged(monkeypatch):
    handler, calls = _routes(titles=[MODERN_TITLE])
    _patch_http(monkeypatch, handler)
    sink = {}
    known = KnownSyncState(earned_counts={MODERN_TITLE_ID: {"earned": 1, "stored": 2}})

    result = await XboxPlatform().fetch(ACCOUNT, known, ProgressReporter(sink))

    assert [c["path"] for c in calls if c["path"].endswith("/achievements")] == []
    assert len(result.games) == 1
    assert result.games[0].achievements == []  # empty = leave stored rows alone
    assert sink == {"games_seen": 1}


async def test_fetch_does_not_skip_modern_title_when_earned_changed(monkeypatch):
    handler, calls = _routes(titles=[MODERN_TITLE])
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={MODERN_TITLE_ID: {"earned": 0, "stored": 2}})

    result = await XboxPlatform().fetch(ACCOUNT, known, ProgressReporter({}))

    assert len(result.games[0].achievements) == 2
    assert len([c for c in calls if c["path"].endswith("/achievements")]) == 1


async def test_fetch_never_skips_360_title_even_when_known_matches(monkeypatch):
    handler, calls = _routes(titles=[LEGACY_TITLE])
    _patch_http(monkeypatch, handler)
    sink = {}
    known = KnownSyncState(earned_counts={LEGACY_TITLE_ID: {"earned": 2, "stored": 2}})

    result = await XboxPlatform().fetch(ACCOUNT, known, ProgressReporter(sink))

    assert len(result.games[0].achievements) == 2
    ach_calls = [c for c in calls if c["path"].endswith("/achievements")]
    assert len(ach_calls) == 1 and ach_calls[0]["contract"] == "1"
    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_corrects_zero_total_from_achievements(monkeypatch):
    title = {
        **MODERN_TITLE,
        "achievement": {
            "totalAchievements": 0,
            "currentAchievements": 0,
            "totalGamerscore": 100,
            "sourceVersion": 2,
        },
        "titleHistory": {"minutesPlayed": 45},
    }
    handler, _ = _routes(titles=[title])
    _patch_http(monkeypatch, handler)

    result = await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter({}))

    game = result.games[0]
    assert game.total_achievements == 2
    assert game.playtime_minutes == 0  # original re-upsert passed playtime 0
    assert game.earned == 0
    assert len(game.achievements) == 2


async def test_fetch_raises_when_not_signed_in(monkeypatch):
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "")
    monkeypatch.setattr(xbox_auth, "load_refresh_token", lambda: None)

    with pytest.raises(RuntimeError, match="Xbox not signed in"):
        await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter({}))


@pytest.mark.parametrize("legacy", [False, True])
async def test_fetch_raises_on_rate_limit(monkeypatch, legacy):
    title = LEGACY_TITLE if legacy else MODERN_TITLE
    handler, _ = _routes(
        titles=[title],
        legacy_status=429 if legacy else 200,
        modern_status=200 if legacy else 429,
    )
    _patch_http(monkeypatch, handler)

    with pytest.raises(RuntimeError, match="Xbox Live rate limit"):
        await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter({}))


async def test_fetch_keeps_game_without_achievements_when_360_achievements_fail(
    monkeypatch, caplog,
):
    handler, _ = _routes(titles=[LEGACY_TITLE], legacy_status=500)
    _patch_http(monkeypatch, handler)
    sink = {}

    with caplog.at_level(logging.WARNING, logger="app.platforms.xbox"):
        result = await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert len(result.games) == 1
    assert result.games[0].achievements == []  # leave stored rows alone
    assert sink == {"games_seen": 1}
    assert any(
        "360 achievements fetch failed" in r.message and "500" in r.message
        for r in caplog.records
    )


async def test_fetch_keeps_game_without_achievements_when_modern_achievements_fail(
    monkeypatch, caplog,
):
    handler, _ = _routes(titles=[MODERN_TITLE], modern_status=503)
    _patch_http(monkeypatch, handler)
    sink = {}

    with caplog.at_level(logging.WARNING, logger="app.platforms.xbox"):
        result = await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert len(result.games) == 1
    assert result.games[0].achievements == []
    assert sink == {"games_seen": 1}
    assert any(
        "Achievements fetch failed" in r.message and "503" in r.message
        for r in caplog.records
    )


async def test_fetch_paginates_360_achievements_with_continuation_token(monkeypatch):
    pages = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if "titleHistory" in request.url.path:
            return httpx.Response(200, json={"titles": [LEGACY_TITLE]})
        params = dict(request.url.params)
        pages.append(params)
        if "continuationToken" not in params:
            return httpx.Response(200, json={
                "achievements": [LEGACY_ACH["achievements"][0]],
                "pagingInfo": {"continuationToken": "page-2"},
            })
        assert params["continuationToken"] == "page-2"
        return httpx.Response(200, json={
            "achievements": [LEGACY_ACH["achievements"][1]],
            "pagingInfo": {},
        })

    _patch_http(monkeypatch, handler)
    result = await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert [a.platform_ach_id for a in result.games[0].achievements] == ["l1", "l2"]
    assert [p.get("continuationToken") for p in pages] == [None, "page-2"]


async def test_fetch_discards_partial_360_page_on_failure(monkeypatch, caplog):
    async def handler(request: httpx.Request) -> httpx.Response:
        if "titleHistory" in request.url.path:
            return httpx.Response(200, json={"titles": [LEGACY_TITLE]})
        params = dict(request.url.params)
        if "continuationToken" not in params:
            return httpx.Response(200, json={
                "achievements": [LEGACY_ACH["achievements"][0]],
                "pagingInfo": {"continuationToken": "page-2"},
            })
        return httpx.Response(500, json={})

    _patch_http(monkeypatch, handler)

    with caplog.at_level(logging.WARNING, logger="app.platforms.xbox"):
        result = await XboxPlatform().fetch(ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert result.games[0].achievements == []
    assert any("360 achievements fetch failed" in r.message for r in caplog.records)


async def test_fetch_resolves_gamertag_to_xuid(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    resolved = []

    async def fake_resolve_gamertag(tokens, gamertag):
        resolved.append((tokens.xuid, gamertag))
        return OWNER_XUID

    monkeypatch.setattr(xbox_auth, "resolve_gamertag", fake_resolve_gamertag)
    account = {"user_id": 1, "external_id": "SomeGamertag", "credentials": {}}

    await XboxPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert resolved == [(SIGNED_IN_XUID, "SomeGamertag")]
    assert all(f"/users/xuid({OWNER_XUID})/" in c["url"] for c in calls)


async def test_fetch_uses_numeric_external_id_as_xuid_without_lookup(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)

    async def fail_resolve_gamertag(tokens, gamertag):
        raise AssertionError("numeric XUID must not trigger a gamertag lookup")

    monkeypatch.setattr(xbox_auth, "resolve_gamertag", fail_resolve_gamertag)
    account = {"user_id": 1, "external_id": OWNER_XUID, "credentials": {}}

    await XboxPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert all(f"/users/xuid({OWNER_XUID})/" in c["url"] for c in calls)


async def test_external_id_then_fetch_resolves_identity_once(monkeypatch):
    handler, calls = _routes(titles=[MODERN_TITLE])
    _patch_http(monkeypatch, handler)
    resolutions = []
    original = XboxPlatform._resolve_identity

    async def counting_resolve(self, account):
        resolutions.append(account["external_id"])
        return await original(self, account)

    monkeypatch.setattr(XboxPlatform, "_resolve_identity", counting_resolve)
    platform = XboxPlatform()
    account = {"user_id": 1, "external_id": OWNER_XUID, "credentials": {}}

    xuid = await platform.external_id_for(account)
    assert xuid == OWNER_XUID
    await platform.fetch(account, KnownSyncState(), ProgressReporter({}))

    assert resolutions == [OWNER_XUID]
    assert all(f"/users/xuid({OWNER_XUID})/" in c["url"] for c in calls)


async def test_fetch_for_other_account_re_resolves_identity_on_reused_instance(monkeypatch):
    handler, calls = _routes(titles=[MODERN_TITLE])
    _patch_http(monkeypatch, handler)
    first = {"user_id": 1, "external_id": "FirstGamertag", "credentials": {}}
    other = {"user_id": 2, "external_id": "OtherGamertag", "credentials": {}}
    first_xuid = OWNER_XUID
    other_xuid = "3333333333333333"
    resolved = []
    exchanged = []

    async def fake_get_tokens(refresh_token):
        n = len(exchanged) + 1
        tokens = XboxTokens(
            xsts_token=f"stub-xsts-{n}",
            user_hash=f"stub-hash-{n}",
            xuid=SIGNED_IN_XUID,
        )
        exchanged.append(tokens)
        return tokens

    async def fake_resolve_gamertag(tokens, gamertag):
        resolved.append((tokens.xsts_token, gamertag))
        return first_xuid if gamertag == "FirstGamertag" else other_xuid

    monkeypatch.setattr(xbox_auth, "get_tokens", fake_get_tokens)
    monkeypatch.setattr(xbox_auth, "resolve_gamertag", fake_resolve_gamertag)
    platform = XboxPlatform()

    assert await platform.external_id_for(first) == first_xuid
    await platform.fetch(other, KnownSyncState(), ProgressReporter({}))

    assert resolved == [
        ("stub-xsts-1", "FirstGamertag"),
        ("stub-xsts-2", "OtherGamertag"),
    ]
    assert all(f"/users/xuid({other_xuid})/" in c["url"] for c in calls)
    assert not any(first_xuid in c["url"] for c in calls)
    assert all(c["auth"] == "XBL3.0 x=stub-hash-2;stub-xsts-2" for c in calls)


@requires_db
async def test_run_platform_sync_persists_synced_games_under_resolved_xuid(monkeypatch, db_conn):
    handler, calls = _routes(titles=[MODERN_TITLE, LEGACY_TITLE])
    token_calls = _patch_http(monkeypatch, handler)

    async def fake_resolve_gamertag(tokens, gamertag):
        assert gamertag == "SomeGamertag"
        return OWNER_XUID

    monkeypatch.setattr(xbox_auth, "resolve_gamertag", fake_resolve_gamertag)

    user = await create_user(db_conn, "xboxuser", "x")
    account = {"user_id": user["id"], "external_id": "SomeGamertag", "credentials": {}}
    platform = XboxPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn,
        "SELECT id, external_id FROM linked_accounts WHERE platform = 'xbox'",
    )
    assert linked["external_id"] == OWNER_XUID
    assert len(token_calls) == 1  # sync/fetch must not exchange tokens twice
    assert all(f"/users/xuid({OWNER_XUID})/" in c["url"] for c in calls)

    pg_modern = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'xbox' AND platform_app_id = %s",
        MODERN_TITLE_ID,
    )
    assert pg_modern["name"] == "Modern Adventure"
    assert pg_modern["xbox_pfn"] == "PFN-MODERN"
    assert pg_modern["store_id"] == "STORE-MODERN"
    assert pg_modern["is_360"] is False

    pg_legacy = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'xbox' AND platform_app_id = %s",
        LEGACY_TITLE_ID,
    )
    assert pg_legacy["xbox_pfn"] is None
    assert pg_legacy["is_360"] is True

    ug = await fetchrow(
        db_conn,
        "SELECT * FROM user_games WHERE linked_account_id = %s AND platform_game_id = %s",
        linked["id"], pg_modern["id"],
    )
    assert ug["earned_achievements"] == 1
    assert ug["total_achievements"] == 2
    assert ug["playtime_minutes"] == 90
    assert ug["last_played_at"] is not None

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, a.icon_url, a.points, a.rarity_pct, "
        "ua.unlocked, ua.unlocked_at "
        "FROM achievements a JOIN user_achievements ua ON ua.achievement_id = a.id "
        "WHERE a.platform_game_id = %s AND ua.linked_account_id = %s "
        "ORDER BY a.platform_ach_id",
        pg_modern["id"], linked["id"],
    )
    assert [(r["platform_ach_id"], r["unlocked"]) for r in rows] == [("m1", True), ("m2", False)]
    assert rows[0]["icon_url"] == "https://img/m1.png"
    assert rows[0]["points"] == 25
    assert rows[0]["rarity_pct"] == 12.5
    assert rows[0]["unlocked_at"] is not None
    assert rows[1]["unlocked_at"] is None

    assert progress == {"games_seen": 2, "achievements_synced": 4}
