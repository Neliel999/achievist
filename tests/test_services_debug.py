"""
Unit tests for app.services.debug — no HTTP, no database.

The debug services own the outbound fetch orchestration and the response
shaping; these tests monkeypatch a fake pool, canned app.db query results,
stub platform tokens/fetches and a fake HTTP client, then assert the shaped
payload and the ServiceError paths. They complement the DB-backed debug
contract tests (tests/test_xbox_360_debug.py, tests/test_debug_contract.py).
"""

import pytest

from app import config
from app import http as http_mod
from app.db.queries import admin as admin_db
from app.platforms import exophase, xbox_auth
from app.platforms.xbox_auth import XboxTokens
from app.services import ServiceError
from app.services import debug as debug_service

SIGNED_IN_XUID = "1111111111111111"
OWNER_XUID = "2222222222222222"
TITLE_ID = "1096157159"
OTHER_TITLE_ID = 1096157999


class _FakeConn:
    """Stand-in connection: the patched query functions never touch it."""


class _FakePool:
    def connection(self):
        class _CM:
            async def __aenter__(self):
                return _FakeConn()

            async def __aexit__(self, *exc):
                return False

        return _CM()


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, handler):
        self._handler = handler
        self.calls: list[str] = []

    async def get(self, url, params=None, headers=None):
        self.calls.append(url)
        return self._handler(url, params or {}, headers or {})


class _ClientCM:
    def __init__(self, client):
        self._client = client

    async def __aenter__(self):
        return self._client

    async def __aexit__(self, *exc):
        return False


def _patch_pool(monkeypatch):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(debug_service, "get_pool", _get_pool)


def _patch_client(monkeypatch, handler) -> _FakeClient:
    client = _FakeClient(handler)
    monkeypatch.setattr(http_mod, "make_client", lambda **_kw: _ClientCM(client))
    return client


def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro


def _forbid_pool(monkeypatch):
    async def _boom():
        raise AssertionError("pool should not be opened before config checks")

    monkeypatch.setattr(debug_service, "get_pool", _boom)


# ── xbox_360_debug ──────────────────────────────────────────────────────────

_STUB_TOKENS = XboxTokens(xsts_token="t", user_hash="h", xuid=SIGNED_IN_XUID)


def _xbox_handler(url, params, headers):
    if "titleHistory" in url:
        return _FakeResponse(200, {"titles": [
            {"titleId": int(TITLE_ID), "name": "Retro Adventure",
             "achievement": {"currentAchievements": 1, "totalAchievements": 10}},
            {"titleId": OTHER_TITLE_ID, "name": "  Retro Adventure  ",
             "achievement": {"currentAchievements": 7, "totalAchievements": 11}},
            {"titleId": 999, "name": "A Completely Different Game",
             "achievement": {"currentAchievements": 2, "totalAchievements": 2}},
        ]})
    if f"/titles/{TITLE_ID}/achievements" in url:
        if headers["x-xbl-contract-version"] == "1":
            return _FakeResponse(200, {"achievements": [{"id": "1"}]})
        return _FakeResponse(403, text="Forbidden")
    if f"/users/xuid({OWNER_XUID})/achievements" in url:
        return _FakeResponse(200, {
            "achievements": [{"id": "2"}],
            "contract": headers["x-xbl-contract-version"],
        })
    raise AssertionError(f"unexpected request: {url}")


async def test_xbox_360_debug_shapes_owner_checks_and_other_titleids(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(admin_db, "get_platform_game_title",
                        returning({"platform_app_id": TITLE_ID, "name": "Retro Adventure"}))
    monkeypatch.setattr(admin_db, "list_platform_game_owners",
                        returning([{"xuid": OWNER_XUID, "display_name": "Pat", "username": "pat"}]))
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "stub-refresh-token")
    monkeypatch.setattr(xbox_auth, "get_tokens", returning(_STUB_TOKENS))
    _patch_client(monkeypatch, _xbox_handler)

    result = await debug_service.xbox_360_debug(5)

    assert result == {
        "game_id": 5,
        "xbox_title_id": TITLE_ID,
        "signed_in_xuid": SIGNED_IN_XUID,
        "title_v1_status": 200,
        "title_v1_sample": {"achievements": [{"id": "1"}]},
        "title_v2_status": 403,
        "title_v2_sample": "Forbidden",
        "accounts_checked": [{
            "xuid": OWNER_XUID,
            "account": "Pat",
            "user_v1_status": 200,
            "user_v1_sample": {"achievements": [{"id": "2"}], "contract": "1"},
            "user_v2_status": 200,
            "user_v2_sample": {"achievements": [{"id": "2"}], "contract": "2"},
            "other_titleids_same_name": [{
                "titleId": OTHER_TITLE_ID,
                "currentAchievements": 7,
                "totalAchievements": 11,
            }],
        }],
    }


async def test_xbox_360_debug_falls_back_to_display_name_then_username(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(admin_db, "get_platform_game_title",
                        returning({"platform_app_id": TITLE_ID, "name": "Retro Adventure"}))
    monkeypatch.setattr(admin_db, "list_platform_game_owners", returning([
        {"xuid": OWNER_XUID, "display_name": None, "username": "pat"},
    ]))
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "stub-refresh-token")
    monkeypatch.setattr(xbox_auth, "get_tokens", returning(_STUB_TOKENS))
    _patch_client(monkeypatch, _xbox_handler)

    result = await debug_service.xbox_360_debug(5)

    assert result["accounts_checked"][0]["account"] == "pat"


async def test_xbox_360_debug_explicit_xuid_overrides_owners(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(admin_db, "get_platform_game_title",
                        returning({"platform_app_id": TITLE_ID, "name": "Retro Adventure"}))
    monkeypatch.setattr(admin_db, "list_platform_game_owners",
                        returning([{"xuid": OWNER_XUID, "display_name": "Pat", "username": "pat"}]))
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "stub-refresh-token")
    monkeypatch.setattr(xbox_auth, "get_tokens", returning(_STUB_TOKENS))

    explicit_xuid = "3333333333333333"

    def handler(url, params, headers):
        if "titleHistory" in url:
            return _FakeResponse(403, text="denied")
        if f"/titles/{TITLE_ID}/achievements" in url:
            return _FakeResponse(404, text="not found")
        if f"/users/xuid({explicit_xuid})/achievements" in url:
            if headers["x-xbl-contract-version"] == "1":
                return _FakeResponse(200, {"achievements": []})
            return _FakeResponse(502, text="bad gateway")
        raise AssertionError(f"unexpected request: {url}")

    client = _patch_client(monkeypatch, handler)

    result = await debug_service.xbox_360_debug(5, explicit_xuid)

    checked = result["accounts_checked"][0]
    assert checked["xuid"] == explicit_xuid
    assert checked["account"] is None
    assert checked["user_v1_sample"] == {"achievements": []}
    assert checked["user_v2_sample"] == "bad gateway"
    assert checked["other_titleids_same_name"] == []
    assert not any(f"xuid({OWNER_XUID})" in url for url in client.calls)


async def test_xbox_360_debug_no_owners_checks_signed_in_account(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(admin_db, "get_platform_game_title",
                        returning({"platform_app_id": TITLE_ID, "name": "Retro Adventure"}))
    monkeypatch.setattr(admin_db, "list_platform_game_owners", returning([]))
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "stub-refresh-token")
    monkeypatch.setattr(xbox_auth, "get_tokens", returning(_STUB_TOKENS))

    def handler(url, params, headers):
        if "titleHistory" in url:
            return _FakeResponse(200, {"titles": []})
        if f"/titles/{TITLE_ID}/achievements" in url:
            return _FakeResponse(404, text="not found")
        if f"/users/xuid({SIGNED_IN_XUID})/achievements" in url:
            return _FakeResponse(200, {"achievements": []})
        raise AssertionError(f"unexpected request: {url}")

    _patch_client(monkeypatch, handler)

    result = await debug_service.xbox_360_debug(5)

    checked = result["accounts_checked"][0]
    assert checked["xuid"] == SIGNED_IN_XUID
    assert checked["account"] == "(signed-in account; no owner found)"
    assert checked["other_titleids_same_name"] == []


async def test_xbox_360_debug_missing_game_is_404(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(admin_db, "get_platform_game_title", returning(None))

    with pytest.raises(ServiceError) as err:
        await debug_service.xbox_360_debug(42)

    assert (err.value.status_code, err.value.detail) == (404, "Game 42 not found")


async def test_xbox_360_debug_unconfigured_is_400(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(admin_db, "get_platform_game_title",
                        returning({"platform_app_id": TITLE_ID, "name": "Retro Adventure"}))
    monkeypatch.setattr(admin_db, "list_platform_game_owners", returning([]))
    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "")
    monkeypatch.setattr(xbox_auth, "load_refresh_token", lambda: None)

    with pytest.raises(ServiceError) as err:
        await debug_service.xbox_360_debug(5)

    assert (err.value.status_code, err.value.detail) == (400, "Xbox not configured")


# ── exophase_debug ──────────────────────────────────────────────────────────

async def test_exophase_debug_shapes_games_and_missing_icon_matches(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "12345")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "stub-token")
    _patch_client(monkeypatch, lambda *_a: _FakeResponse(500))

    seen = {}

    async def fake_fetch_games_list(self, client):
        seen.update(player_id=self.player_id, access_token=self.access_token)
        return [
            {"title": "Halo 3", "master_id": 777, "is_360": True},
            {"title": "Project Gotham Racing 4", "master_id": 555, "is_360": False},
            {"title": "Project Gotham Racing 3", "master_id": 444, "is_360": True},
        ]

    monkeypatch.setattr(exophase.ExophaseService, "fetch_games_list", fake_fetch_games_list)
    monkeypatch.setattr(admin_db, "list_xbox_games_by_missing_icons", returning([
        {"name": "Halo 3", "missing_icons": 2},
        {"name": "PGR 4", "missing_icons": 1},
        {"name": "PGR 3", "missing_icons": 0},
        {"name": "Unknown Game", "missing_icons": 0},
    ]))

    result = await debug_service.exophase_debug()

    assert seen == {"player_id": "12345", "access_token": "stub-token"}
    assert result == {
        "exophase_total_games": 3,
        "exophase_360_games": 2,
        "exophase_360_titles": ["Halo 3", "Project Gotham Racing 3"],
        "db_xbox_games_with_missing_icons": [
            {
                "db_game": "Halo 3",
                "slug": "halo-3",
                "exo_slug": None,
                "missing_icons": 2,
                "exophase_match": 777,
                "is_360_match": 777,
            },
            {
                "db_game": "PGR 4",
                "slug": "pgr-4",
                "exo_slug": "project-gotham-racing-4",
                "missing_icons": 1,
                "exophase_match": 555,
                "is_360_match": None,
            },
            {
                "db_game": "PGR 3",
                "slug": "pgr-3",
                "exo_slug": "project-gotham-racing-3",
                "missing_icons": 0,
                "exophase_match": 444,
                "is_360_match": 444,
            },
            {
                "db_game": "Unknown Game",
                "slug": "unknown-game",
                "exo_slug": None,
                "missing_icons": 0,
                "exophase_match": None,
                "is_360_match": None,
            },
        ],
    }


async def test_exophase_debug_missing_player_id_is_500(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "")
    _forbid_pool(monkeypatch)

    with pytest.raises(ServiceError) as err:
        await debug_service.exophase_debug()

    assert (err.value.status_code, err.value.detail) == (500, "EXOPHASE_PLAYER_ID not configured")


async def test_exophase_debug_missing_access_token_is_500(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "12345")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "")
    _forbid_pool(monkeypatch)

    with pytest.raises(ServiceError) as err:
        await debug_service.exophase_debug()

    assert (err.value.status_code, err.value.detail) == (
        500,
        "EXOPHASE_ACCESS_TOKEN not set — copy the ACCESS_TOKEN cookie from your browser on exophase.com",
    )


async def test_exophase_debug_upstream_failure_is_502(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "12345")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "stub-token")
    _patch_client(monkeypatch, lambda *_a: _FakeResponse(500))

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("exophase unreachable")

    monkeypatch.setattr(exophase.ExophaseService, "fetch_games_list", _boom)

    with pytest.raises(ServiceError) as err:
        await debug_service.exophase_debug()

    assert (err.value.status_code, err.value.detail) == (502, "Games list fetch failed: exophase unreachable")
    assert "stub-token" not in err.value.detail
