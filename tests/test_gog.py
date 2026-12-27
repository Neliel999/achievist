"""
Tests for app/platforms/gog.py — direct GOG sync (no Exophase middleman):
per-user OAuth tokens via app/platforms/gog_auth.py, owned library from
embed.gog.com/user/data/games, per-game achievements from
gameplay.gog.com/clients/{clientId}/users/{userId}/achievements, with the
per-game client id resolved from gogdb.org build data and cached in
platform_games.gog_client_id.

All GOG HTTP is mocked at the module-function level (gog_module.fetch_* /
gog_auth.refresh); stub tokens only — no real endpoints or credentials.
"""

import time
from datetime import datetime, timezone

import httpx
import pytest

from app import config
from app.platforms import gog_auth
from app.platforms.base import KnownSyncState, ProgressReporter
from app.db import fetch, fetchrow
from app.db.repositories.accounts import get_account, upsert_account, upsert_linked_account
from app.db.repositories.games import get_platform_game_by_key, upsert_platform_game, upsert_user_game
from app.db.repositories.repair import repair_legacy_gog_exophase_rows
from app.db.repositories.users import create_user
from app.platforms import gog as gog_module
from app.platforms.gog import GOGPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db


# ── Pure auth helpers (no DB) ────────────────────────────────────────────────


def test_extract_code_from_url():
    url = "https://embed.gog.com/on_login_success?origin=client&code=abc123XYZ_-"
    assert gog_auth.extract_code(url) == "abc123XYZ_-"


def test_extract_code_bare():
    assert gog_auth.extract_code("  abc123  ") == "abc123"


def test_extract_code_garbage_raises():
    with pytest.raises(RuntimeError, match="code"):
        gog_auth.extract_code("https://example.com/nope")


def test_authorize_url_uses_galaxy_client_and_fixed_redirect():
    url = gog_auth.authorize_url()
    assert url.startswith("https://auth.gog.com/auth?")
    assert f"client_id={config.GOG_CLIENT_ID}" in url
    assert "redirect_uri=https%3A%2F%2Fembed.gog.com%2Fon_login_success%3Forigin%3Dclient" in url
    assert "response_type=code" in url


async def test_missing_refresh_token_raises():
    with pytest.raises(RuntimeError, match="refresh token"):
        await GOGPlatform().fetch(
            {"id": 1, "user_id": 1, "external_id": "1", "credentials": {}},
            KnownSyncState(), ProgressReporter({}),
        )


# ── Sync (DB-backed, GOG HTTP mocked) ────────────────────────────────────────


ACH_ITEMS = [
    {"achievement_id": "ach-1", "achievement_key": "k1", "name": "First Catch",
     "description": "d1", "image_url_unlocked": "https://cdn/a.png",
     "image_url_locked": "https://cdn/a-locked.png", "rarity": 70.0,
     "date_unlocked": "2024-01-02T15:04:05+0000", "visible": True},
    {"achievement_id": "ach-2", "achievement_key": "k2", "name": "Collector",
     "description": "d2", "image_url_unlocked": "https://cdn/b.png",
     "image_url_locked": "https://cdn/b-locked.png", "rarity": 30.0,
     "date_unlocked": None, "visible": True},
]


async def _owned(client, token):
    return [1207658924, 999999999]  # second product has no gogdb entry -> skipped


async def _product_info(client, product_id):
    if product_id == 1207658924:
        return {"client_id": "48384666369469807", "title": "DREDGE", "cover": "https://cdn/cover.png"}
    return None


async def _achievements(client, client_id, user_id, token):
    assert client_id == "48384666369469807"
    assert user_id == "goguser1"
    return ACH_ITEMS


async def _make_account(db_conn, creds):
    user = await create_user(db_conn, "parent", "x")
    account_id = await upsert_account(db_conn, user["id"], "gog", "goguser1", creds, "goguser")
    return {
        "id": account_id,
        "user_id": user["id"],
        "external_id": "goguser1",
        "credentials": creds,
    }


def _patch_gog_http(monkeypatch):
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    monkeypatch.setattr(gog_module, "fetch_owned_product_ids", _owned)
    monkeypatch.setattr(gog_module, "fetch_product_info", _product_info)
    monkeypatch.setattr(gog_module, "fetch_achievements", _achievements)
    # no real network: no profile stats unless a test overrides these
    async def no_user_data(token):
        return {}
    async def no_stats(client, username):
        return {}
    monkeypatch.setattr(gog_auth, "fetch_user_data", no_user_data)
    monkeypatch.setattr(gog_module, "fetch_profile_game_stats", no_stats)


# ── fetch() contract (DB-free, HTTP via MockTransport) ───────────────────────


_ACCOUNT = {
    "id": 7,
    "user_id": 1,
    "external_id": "goguser1",
    "credentials": {"refresh_token": "rt", "access_token": "at", "token_expires_at": 9999999999},
}


def _patch_mock_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        gog_module, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _patch_auth(monkeypatch, *, access_token="at", new_credentials=None, user_data=None):
    """Deterministic token rotation / userData lookups (no auth HTTP)."""
    async def fake_get_access_token(credentials):
        return access_token, (new_credentials if new_credentials is not None else credentials)

    async def fake_user_data(token):
        assert token == access_token
        return user_data or {}

    monkeypatch.setattr(gog_auth, "get_access_token", fake_get_access_token)
    monkeypatch.setattr(gog_auth, "fetch_user_data", fake_user_data)


def _mock_gog_routes(calls, *, owned=("1207658924", "999999999"),
                     items_by_client=None, stats_pages=None,
                     games_status=200, achievements_status=200):
    """Handler for all four GOG endpoint families, recording every request."""
    items_by_client = items_by_client if items_by_client is not None else {
        "48384666369469807": ACH_ITEMS,
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        calls.append((
            host, path, dict(request.url.params),
            request.headers.get("Authorization"), request.headers.get("X-Gog-Lc"),
        ))
        if host == "embed.gog.com" and path == "/user/data/games":
            if games_status != 200:
                return httpx.Response(games_status, json={})
            return httpx.Response(200, json={"owned": list(owned)})
        if host == "www.gogdb.org":
            if path == "/data/products/1207658924/product.json":
                return httpx.Response(200, json={
                    "title": "DREDGE", "image_boxart": "//cdn/cover.png",
                    "builds": [{"id": 777, "date_published": "2024-01-01", "listed": True}],
                })
            if path == "/data/products/1207658924/builds/777.json":
                return httpx.Response(200, json={"clientId": "48384666369469807"})
            return httpx.Response(404)
        if host == "gameplay.gog.com":
            if achievements_status != 200:
                return httpx.Response(achievements_status, json={})
            client_id = path.strip("/").split("/")[1]
            return httpx.Response(200, json={"items": items_by_client.get(client_id, [])})
        if host == "www.gog.com":
            pages = stats_pages or [{"pages": 1, "_embedded": {"items": []}}]
            return httpx.Response(200, json=pages[int(request.url.params.get("page", "1")) - 1])
        return httpx.Response(404)

    return handler


async def test_fetch_maps_games_achievements_playtime_and_progress(monkeypatch):
    calls = []
    stats_pages = [{"pages": 1, "_embedded": {"items": [
        _stats_item("1207658924", 8863, "2022-07-26T06:38:11+00:00"),
    ]}}]
    _patch_mock_http(monkeypatch, _mock_gog_routes(calls, stats_pages=stats_pages))
    _patch_auth(monkeypatch, user_data={"userId": "goguser1", "username": "goguser"})
    sink = {}

    result = await GOGPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert result.credentials is None  # credentials unchanged -> nothing to persist
    assert len(result.games) == 1
    game = result.games[0]
    assert game.platform_app_id == "1207658924"
    assert game.name == "DREDGE"
    assert game.icon_url == "https://cdn/cover.png"
    assert game.total_achievements == 2
    assert game.earned == 1
    assert game.playtime_minutes == 8863
    assert game.last_played_at == datetime(2022, 7, 26, 6, 38, 11, tzinfo=timezone.utc)
    assert game.gog_client_id == "48384666369469807"

    assert [a.platform_ach_id for a in game.achievements] == ["ach-1", "ach-2"]
    earned, locked = game.achievements
    assert earned.name == "First Catch"
    assert earned.description == "d1"
    assert earned.unlocked is True
    assert earned.unlocked_at == datetime(2024, 1, 2, 15, 4, 5, tzinfo=timezone.utc)
    assert earned.icon_url == "https://cdn/a.png"  # unlocked icon when unlocked
    assert earned.rarity_pct == 70.0 and isinstance(earned.rarity_pct, float)
    assert locked.unlocked is False and locked.unlocked_at is None
    assert locked.icon_url == "https://cdn/b-locked.png"  # locked icon when locked
    assert locked.rarity_pct == 30.0

    assert sink == {"games_seen": 2, "achievements_synced": 2}
    embed = [c for c in calls if c[0] == "embed.gog.com"]
    assert embed[0][1] == "/user/data/games"
    assert embed[0][3] == "Bearer at"
    play = [c for c in calls if c[0] == "gameplay.gog.com"]
    assert [c[1] for c in play] == ["/clients/48384666369469807/users/goguser1/achievements"]
    assert play[0][3] == "Bearer at"
    assert play[0][4] == "en"
    assert any(c[0] == "www.gog.com" and c[1] == "/u/goguser/games/stats" for c in calls)


async def test_fetch_reuses_catalog_and_skips_gogdb(monkeypatch):
    calls = []
    _patch_mock_http(monkeypatch, _mock_gog_routes(calls, owned=("1207658924",)))
    _patch_auth(monkeypatch)
    known = KnownSyncState(gog_catalog={
        "1207658924": {
            "gog_client_id": "48384666369469807",
            "name": "DREDGE",
            "icon_url": "https://cdn/cached.png",
        },
    })

    result = await GOGPlatform().fetch(_ACCOUNT, known, ProgressReporter({}))

    assert len(result.games) == 1
    game = result.games[0]
    assert game.name == "DREDGE"
    assert game.icon_url == "https://cdn/cached.png"
    assert game.gog_client_id == "48384666369469807"
    assert game.playtime_minutes == 0  # no username -> no profile stats
    # no profile lastSession -> unlock-time fallback
    assert game.last_played_at == datetime(2024, 1, 2, 15, 4, 5, tzinfo=timezone.utc)

    # gogdb round-trip and profile stats skipped; cached client id drives gameplay
    assert [(c[0], c[1]) for c in calls] == [
        ("embed.gog.com", "/user/data/games"),
        ("gameplay.gog.com", "/clients/48384666369469807/users/goguser1/achievements"),
    ]


async def test_fetch_returns_rotated_credentials(monkeypatch):
    calls = []
    rotated = {"refresh_token": "rt-new", "access_token": "at-new", "token_expires_at": 123456}
    _patch_mock_http(monkeypatch, _mock_gog_routes(calls, owned=()))
    _patch_auth(monkeypatch, access_token="at-new", new_credentials=rotated)
    account = {"id": 7, "user_id": 1, "external_id": "goguser1",
               "credentials": {"refresh_token": "rt-old"}}

    result = await GOGPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert result.credentials == rotated
    assert result.games == []
    assert calls[0][3] == "Bearer at-new"  # rotated access token used for the library call


async def test_fetch_skips_achievementless_and_unresolvable_products(monkeypatch):
    calls = []
    _patch_mock_http(monkeypatch, _mock_gog_routes(
        calls, owned=("1207658924", "999999999"),
        items_by_client={"48384666369469807": []},
    ))
    _patch_auth(monkeypatch)
    sink = {}

    result = await GOGPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert result.games == []
    # the achievement-less product still reached the achievements endpoint
    gameplay = [c for c in calls if c[0] == "gameplay.gog.com"]
    assert [c[1] for c in gameplay] == [
        "/clients/48384666369469807/users/goguser1/achievements",
    ]
    # 999999999 has no gogdb entry -> skipped before the achievements call
    assert sink == {"games_seen": 2}  # achievements_synced must NOT tick for skipped products


async def test_fetch_achievements_failure_skips_product(monkeypatch):
    calls = []
    _patch_mock_http(monkeypatch, _mock_gog_routes(
        calls, owned=("1207658924",), achievements_status=500,
    ))
    _patch_auth(monkeypatch)

    result = await GOGPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert result.games == []
    assert any(c[0] == "gameplay.gog.com" for c in calls)


async def test_fetch_library_failure_raises(monkeypatch):
    calls = []
    _patch_mock_http(monkeypatch, _mock_gog_routes(calls, games_status=503))
    _patch_auth(monkeypatch)

    with pytest.raises(RuntimeError, match=r"GOG library request failed \(503\)"):
        await GOGPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))


@requires_db
async def test_sync_upserts_games_and_achievements(monkeypatch, db_conn):
    _patch_gog_http(monkeypatch)
    creds = {
        "refresh_token": "rt",
        "access_token": "at",
        "token_expires_at": int(time.time()) + 3600,  # valid -> no refresh call
    }
    account = await _make_account(db_conn, creds)

    await run_platform_sync(GOGPlatform(), account, db_conn)
    await db_conn.commit()

    pg = await get_platform_game_by_key(db_conn, "gog", "1207658924")
    assert pg is not None
    assert pg["name"] == "DREDGE"
    assert pg["icon_url"] == "https://cdn/cover.png"
    assert pg["total_achievements"] == 2
    assert pg["gog_client_id"] == "48384666369469807"  # cached for next sync
    # the DLC-ish product without gogdb data must not appear
    assert await get_platform_game_by_key(db_conn, "gog", "999999999") is None

    linked_id = account["id"]
    row = await fetchrow(
        db_conn,
        "SELECT ug.earned_achievements, ug.total_achievements, ug.last_played_at "
        "FROM user_games ug JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s AND pg.platform_app_id = %s",
        linked_id, "1207658924",
    )
    assert row["earned_achievements"] == 1
    assert row["total_achievements"] == 2
    assert row["last_played_at"] is not None

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, a.name, a.icon_url, a.rarity_pct, ua.unlocked, ua.unlocked_at "
        "FROM user_achievements ua JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE ua.linked_account_id = %s ORDER BY a.platform_ach_id",
        linked_id,
    )
    assert [r["platform_ach_id"] for r in rows] == ["ach-1", "ach-2"]
    assert rows[0]["unlocked"] is True
    assert rows[0]["unlocked_at"] is not None
    assert rows[0]["icon_url"] == "https://cdn/a.png"  # unlocked icon when unlocked
    assert float(rows[0]["rarity_pct"]) == 70.0
    assert rows[1]["unlocked"] is False
    assert rows[1]["unlocked_at"] is None
    assert rows[1]["icon_url"] == "https://cdn/b-locked.png"  # locked icon when locked


@requires_db
async def test_second_sync_uses_cached_client_id(monkeypatch, db_conn):
    _patch_gog_http(monkeypatch)
    creds = {"refresh_token": "rt", "access_token": "at", "token_expires_at": int(time.time()) + 3600}
    account = await _make_account(db_conn, creds)
    await run_platform_sync(GOGPlatform(), account, db_conn)
    await db_conn.commit()

    async def boom(client, product_id):
        if product_id == 1207658924:
            raise AssertionError("gogdb must not be refetched when gog_client_id is cached")
        return None  # products without achievements have no row, so they are re-probed (by design)

    monkeypatch.setattr(gog_module, "fetch_product_info", boom)
    await run_platform_sync(GOGPlatform(), account, db_conn)  # second run: client id from DB cache
    await db_conn.commit()
    pg = await get_platform_game_by_key(db_conn, "gog", "1207658924")
    assert pg is not None and pg["gog_client_id"] == "48384666369469807"
    row = await fetchrow(
        db_conn,
        "SELECT ug.earned_achievements, ug.total_achievements FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s AND pg.platform_app_id = %s",
        account["id"], "1207658924",
    )
    assert row["earned_achievements"] == 1 and row["total_achievements"] == 2


@requires_db
async def test_refresh_token_rotation_persisted(monkeypatch, db_conn):
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    async def no_user_data(token):
        return {}
    monkeypatch.setattr(gog_auth, "fetch_user_data", no_user_data)

    async def fake_refresh(refresh_token):
        assert refresh_token == "rt-old"
        return {"access_token": "at-new", "refresh_token": "rt-new", "expires_in": 3600, "user_id": "goguser1"}

    async def no_games(client, token):
        assert token == "at-new"
        return []

    monkeypatch.setattr(gog_auth, "refresh", fake_refresh)
    monkeypatch.setattr(gog_module, "fetch_owned_product_ids", no_games)

    account = await _make_account(db_conn, {"refresh_token": "rt-old"})
    await run_platform_sync(GOGPlatform(), account, db_conn)
    await db_conn.commit()

    row = await get_account(db_conn, account["id"], account["user_id"])
    assert row["credentials"]["refresh_token"] == "rt-new"
    assert row["credentials"]["access_token"] == "at-new"


@requires_db
async def test_legacy_exophase_rows_repaired(db_conn):
    user = await create_user(db_conn, "parent", "x")
    linked_id = await upsert_linked_account(db_conn, user["id"], "gog", "goguser1")
    old_pg = await upsert_platform_game(db_conn, "gog", "dredge-gog", "DREDGE", None, 3)
    new_pg = await upsert_platform_game(db_conn, "gog", "1207658924", "DREDGE", None, 2)
    await upsert_user_game(db_conn, linked_id, old_pg, 0, 1, 3, None)
    await upsert_user_game(db_conn, linked_id, new_pg, 0, 2, 2, None)

    await repair_legacy_gog_exophase_rows(db_conn, linked_id)
    await db_conn.commit()

    assert await get_platform_game_by_key(db_conn, "gog", "dredge-gog") is None
    assert await get_platform_game_by_key(db_conn, "gog", "1207658924") is not None
    remaining = await fetch(
        db_conn,
        "SELECT platform_game_id FROM user_games WHERE linked_account_id = %s",
        linked_id,
    )
    assert [r["platform_game_id"] for r in remaining] == [new_pg]


# ── Profile gameplay stats (public profile HAL endpoint) ────────────────────


class _FakeResp:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, pages):
        self._pages = pages  # list of _FakeResp, indexed by page-1
        self.requests = []

    async def get(self, url, params=None):
        self.requests.append((url, params))
        return self._pages[(params or {}).get("page", 1) - 1]


def _stats_item(product_id, playtime, last_session):
    return {
        "game": {"id": product_id, "title": "T", "url": "/en/game/t",
                 "achievementSupport": True, "image": "https://cdn/t.png"},
        "stats": {"48384666369469807": {"playtime": playtime, "lastSession": last_session}},
    }


async def test_fetch_profile_game_stats_paginates_and_maps(monkeypatch):
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    pages = [
        _FakeResp(200, {"page": 1, "pages": 2, "total": 4, "_embedded": {"items": [
            _stats_item("111", 15, "2026-11-02T22:59:23+00:00"),
            _stats_item("222", 8863, "2022-07-26T06:38:11+00:00"),
        ]}}),
        _FakeResp(200, {"page": 2, "pages": 2, "total": 4, "_embedded": {"items": [
            _stats_item("333", 0, None),
            {"game": {"id": "444"}, "stats": {"48384666369469807": {"playtime": None}}},  # no playtime -> skipped
            {"game": {}, "stats": {}},  # no product id -> skipped
        ]}}),
    ]
    client = _FakeClient(pages)
    stats = await gog_module.fetch_profile_game_stats(client, "someuser")
    assert client.requests[0][0] == "https://www.gog.com/u/someuser/games/stats"
    assert [p["page"] for _, p in client.requests] == [1, 2]
    assert set(stats) == {"111", "222", "333"}
    assert stats["222"]["playtime_minutes"] == 8863
    assert stats["222"]["last_played"] == datetime(2022, 7, 26, 6, 38, 11, tzinfo=timezone.utc)
    assert stats["111"]["playtime_minutes"] == 15
    assert stats["333"]["playtime_minutes"] == 0 and stats["333"]["last_played"] is None


async def test_fetch_profile_game_stats_hidden_profile_returns_empty(monkeypatch):
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    client = _FakeClient([_FakeResp(403)])
    assert await gog_module.fetch_profile_game_stats(client, "privateuser") == {}
    assert len(client.requests) == 1  # stops after the first page


async def test_fetch_profile_game_stats_single_page_not_refetched(monkeypatch):
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    pages = [_FakeResp(200, {"page": 1, "pages": 1, "_embedded": {"items": [_stats_item("1", 5, None)]}})]
    client = _FakeClient(pages)
    stats = await gog_module.fetch_profile_game_stats(client, "u")
    assert set(stats) == {"1"} and len(client.requests) == 1


@requires_db
async def test_sync_writes_profile_playtime(monkeypatch, db_conn):
    _patch_gog_http(monkeypatch)

    async def user_data(token):
        return {"userId": "goguser1", "username": "goguser"}

    async def stats(client, username):
        assert username == "goguser"
        return {"1207658924": {"playtime_minutes": 8863,
                               "last_played": datetime(2022, 7, 26, 6, 38, 11, tzinfo=timezone.utc)}}

    monkeypatch.setattr(gog_auth, "fetch_user_data", user_data)
    monkeypatch.setattr(gog_module, "fetch_profile_game_stats", stats)
    creds = {"refresh_token": "rt", "access_token": "at", "token_expires_at": int(time.time()) + 3600}
    account = await _make_account(db_conn, creds)

    await run_platform_sync(GOGPlatform(), account, db_conn)
    await db_conn.commit()

    row = await fetchrow(
        db_conn,
        "SELECT ug.playtime_minutes, ug.last_played_at FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s AND pg.platform_app_id = %s",
        account["id"], "1207658924",
    )
    assert row["playtime_minutes"] == 8863
    assert row["last_played_at"] == datetime(2022, 7, 26, 6, 38, 11, tzinfo=timezone.utc)


@requires_db
async def test_sync_without_profile_stats_keeps_playtime_zero(monkeypatch, db_conn):
    _patch_gog_http(monkeypatch)  # fetch_user_data -> {}, fetch_profile_game_stats -> {}
    creds = {"refresh_token": "rt", "access_token": "at", "token_expires_at": int(time.time()) + 3600}
    account = await _make_account(db_conn, creds)

    await run_platform_sync(GOGPlatform(), account, db_conn)
    await db_conn.commit()

    row = await fetchrow(
        db_conn,
        "SELECT ug.playtime_minutes FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s AND pg.platform_app_id = %s",
        account["id"], "1207658924",
    )
    assert row["playtime_minutes"] == 0


@requires_db
async def test_run_platform_sync_persists_rows_credentials_and_maintenance(monkeypatch, db_conn):
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    rotated = {"refresh_token": "rt-new", "access_token": "at-new", "token_expires_at": 9999999999}

    async def fake_get_access_token(credentials):
        assert credentials == {"refresh_token": "rt-old"}
        return "at-new", rotated

    async def no_user_data(token):
        return {}

    async def no_stats(client, username):
        return {}

    monkeypatch.setattr(gog_auth, "get_access_token", fake_get_access_token)
    monkeypatch.setattr(gog_auth, "fetch_user_data", no_user_data)
    monkeypatch.setattr(gog_module, "fetch_owned_product_ids", _owned)
    monkeypatch.setattr(gog_module, "fetch_product_info", _product_info)
    monkeypatch.setattr(gog_module, "fetch_achievements", _achievements)
    monkeypatch.setattr(gog_module, "fetch_profile_game_stats", no_stats)

    account = await _make_account(db_conn, {"refresh_token": "rt-old"})
    user_id, linked_id = account["user_id"], account["id"]

    # stale linked account from an older keying + legacy Exophase-slug rows
    stale_id = await upsert_linked_account(db_conn, user_id, "gog", "legacy-exophase-id")
    assert stale_id != linked_id
    legacy_pg = await upsert_platform_game(db_conn, "gog", "dredge-gog", "DREDGE", None, 3)
    await upsert_user_game(db_conn, linked_id, legacy_pg, 0, 1, 3, None)

    platform = GOGPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)
    await db_conn.commit()

    # replace_other_accounts: only the current account row survives
    linked_rows = await fetch(
        db_conn, "SELECT id FROM linked_accounts WHERE user_id = %s AND platform = 'gog'", user_id,
    )
    assert [r["id"] for r in linked_rows] == [linked_id]

    # rotated credentials persisted onto the account row
    stored = await get_account(db_conn, linked_id, user_id)
    assert stored["credentials"] == rotated

    # repair_legacy_gog_rows: the Exophase-slug game row is gone
    assert await get_platform_game_by_key(db_conn, "gog", "dredge-gog") is None
    assert await get_platform_game_by_key(db_conn, "gog", "999999999") is None

    pg = await get_platform_game_by_key(db_conn, "gog", "1207658924")
    assert pg is not None
    assert pg["name"] == "DREDGE"
    assert pg["gog_client_id"] == "48384666369469807"

    ug = await fetchrow(
        db_conn,
        "SELECT ug.earned_achievements, ug.total_achievements, ug.playtime_minutes, ug.last_played_at "
        "FROM user_games ug WHERE ug.linked_account_id = %s AND ug.platform_game_id = %s",
        linked_id, pg["id"],
    )
    assert ug["earned_achievements"] == 1
    assert ug["total_achievements"] == 2
    assert ug["playtime_minutes"] == 0
    assert ug["last_played_at"] == datetime(2024, 1, 2, 15, 4, 5, tzinfo=timezone.utc)

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, ua.unlocked FROM achievements a "
        "JOIN user_achievements ua ON ua.achievement_id = a.id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        pg["id"],
    )
    assert [(r["platform_ach_id"], r["unlocked"]) for r in rows] == [
        ("ach-1", True), ("ach-2", False),
    ]
    assert progress == {"games_seen": 2, "achievements_synced": 2}
