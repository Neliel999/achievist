"""DB-free unit tests for the user-level art service (app/services/art.py).

The service owns the SteamGridDB search (numeric-ID and autocomplete paths)
and the manual art overrides behind the user-level sgdb-search/sgdb-set/
art-set routes. These tests monkeypatch the HTTP client factory and the DB
functions where they are defined and assert shaped payloads, validation and
write arguments (no HTTP, no Postgres).
"""

import httpx
import pytest

from app import config
from app import http as http_mod
from app.db.repositories import art as art_db
from app.services import ServiceError
from app.services import art as art_service


class _FakeConn:
    """Stand-in connection: the patched DB functions never touch it."""


class _FakePool:
    def connection(self):
        class _CM:
            async def __aenter__(self):
                return _FakeConn()

            async def __aexit__(self, *exc):
                return False

        return _CM()


def _patch_pool(monkeypatch):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(art_service, "get_pool", _get_pool)


def _forbid_pool(monkeypatch):
    async def _boom():
        raise AssertionError("pool should not be opened before validation/config checks")

    monkeypatch.setattr(art_service, "get_pool", _boom)


def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro


def _sgdb_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if "/search/autocomplete/" in path:
        # six entries: the service must only fetch art for the first five
        return httpx.Response(200, json={
            "data": [{"id": i, "name": f"Game {i}"} for i in range(1, 7)],
        })
    game_id = path.rsplit("/", 1)[-1]
    if "/heroes/game/" in path:
        return httpx.Response(200, json={"data": [{"url": f"https://cdn/{game_id}/hero.png"}]})
    if "/grids/game/" in path:
        dims = request.url.params.get("dimensions")
        if dims == "600x900":
            return httpx.Response(200, json={"data": [{"url": f"https://cdn/{game_id}/vert.png"}]})
        return httpx.Response(200, json={
            "data": [{"url": f"https://cdn/{game_id}/grid-{dims}.png"}],
        })
    if "/icons/game/" in path:
        return httpx.Response(200, json={"data": [{"url": f"https://cdn/{game_id}/icon.png"}]})
    raise AssertionError(f"unexpected request: {request.url}")


def _patch_sgdb_client(monkeypatch, handler=None):
    monkeypatch.setattr(
        http_mod,
        "make_client",
        lambda **_kw: httpx.AsyncClient(transport=httpx.MockTransport(handler or _sgdb_handler)),
    )


# ── sgdb_search ──────────────────────────────────────────────────────────────

async def test_sgdb_search_numeric_id_fetches_art_directly(monkeypatch):
    monkeypatch.setattr(config, "SGDB_API_KEY", "test-key")
    _patch_sgdb_client(monkeypatch)

    result = await art_service.sgdb_search(" 7 ")

    assert result == {"games": [{
        "id": 7,
        "name": "Game ID 7",
        "heroes": ["https://cdn/7/hero.png"],
        "grids": ["https://cdn/7/grid-460x215.png", "https://cdn/7/grid-920x430.png"],
        "verticals": ["https://cdn/7/vert.png"],
        "icons": ["https://cdn/7/icon.png"],
    }]}


async def test_sgdb_search_autocomplete_returns_art_for_top_five(monkeypatch):
    monkeypatch.setattr(config, "SGDB_API_KEY", "test-key")
    _patch_sgdb_client(monkeypatch)

    result = await art_service.sgdb_search("halo")

    assert [g["id"] for g in result["games"]] == [1, 2, 3, 4, 5]
    assert result["games"][0] == {
        "id": 1,
        "name": "Game 1",
        "heroes": ["https://cdn/1/hero.png"],
        "grids": ["https://cdn/1/grid-460x215.png", "https://cdn/1/grid-920x430.png"],
        "verticals": ["https://cdn/1/vert.png"],
        "icons": ["https://cdn/1/icon.png"],
    }


async def test_sgdb_search_without_key_is_500(monkeypatch):
    monkeypatch.setattr(config, "SGDB_API_KEY", "")

    def boom(**_kw):
        raise AssertionError("HTTP client should not be built without a key")

    monkeypatch.setattr(http_mod, "make_client", boom)

    with pytest.raises(ServiceError) as err:
        await art_service.sgdb_search("halo")

    assert err.value.status_code == 500
    assert err.value.detail == "SGDB not configured"


# ── set_sgdb_cover ───────────────────────────────────────────────────────────

async def test_set_sgdb_cover_writes_cover_url(monkeypatch):
    _patch_pool(monkeypatch)
    calls = []

    async def fake_set(conn, platform_game_id, cover_url):
        calls.append((platform_game_id, cover_url))

    monkeypatch.setattr(art_db, "set_sgdb_cover", fake_set)

    await art_service.set_sgdb_cover(42, "https://cdn/cover.png")

    assert calls == [(42, "https://cdn/cover.png")]


# ── set_game_art ─────────────────────────────────────────────────────────────

async def test_set_game_art_unknown_field_is_400(monkeypatch):
    _forbid_pool(monkeypatch)

    with pytest.raises(ServiceError) as err:
        await art_service.set_game_art(1, "wallpaper", "https://cdn/x.png")

    assert err.value.status_code == 400
    assert err.value.detail == "field must be 'cover', 'portrait' or 'icon'"


async def test_set_game_art_non_http_url_is_400(monkeypatch):
    _forbid_pool(monkeypatch)

    with pytest.raises(ServiceError) as err:
        await art_service.set_game_art(1, "icon", "ftp://cdn/x.png")

    assert err.value.status_code == 400
    assert err.value.detail == "url must be empty (reset) or an http(s) URL"


async def test_set_game_art_unknown_game_is_404(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(art_db, "set_game_art", returning(None))

    with pytest.raises(ServiceError) as err:
        await art_service.set_game_art(999, "icon", "https://cdn/x.png")

    assert err.value.status_code == 404
    assert err.value.detail == "game not found"


async def test_set_game_art_updates_override(monkeypatch):
    _patch_pool(monkeypatch)
    calls = []

    async def fake_set(conn, platform_game_id, field, url):
        calls.append((platform_game_id, field, url))
        return platform_game_id

    monkeypatch.setattr(art_db, "set_game_art", fake_set)

    await art_service.set_game_art(5, "portrait", "https://cdn/p.png")

    assert calls == [(5, "portrait", "https://cdn/p.png")]


# ── sgdb-search query encoding / sgdb-set scheme validation ──────────────────

async def test_sgdb_search_encodes_the_query_into_one_segment(monkeypatch):
    """A name with '/', '?' or '#' must not alter the upstream URL path — and
    '../' must not steer the request to other SGDB endpoints under our key."""
    monkeypatch.setattr(config, "SGDB_API_KEY", "test-key")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        # str(url) keeps the percent-encoded form; url.path would decode %2F
        seen.append(str(request.url))
        if "/search/autocomplete/" in request.url.path:
            return httpx.Response(200, json={"data": [{"id": 7, "name": "Halo 3/ODST"}]})
        return httpx.Response(200, json={"data": [{"url": "https://cdn/x.png"}]})

    _patch_sgdb_client(monkeypatch, handler)

    result = await art_service.sgdb_search("../halo 3/ODST?x=1#frag")

    assert [g["name"] for g in result["games"]] == ["Halo 3/ODST"]
    # the whole query arrived percent-encoded as one autocomplete segment —
    # no traversal into other endpoints, no query/fragment injection
    assert seen[0].endswith("/search/autocomplete/..%2Fhalo%203%2FODST%3Fx%3D1%23frag")
    # and the follow-up art fetch went to game 7's endpoint, not a steered path
    assert any("/heroes/game/7" in u for u in seen[1:])


async def test_set_sgdb_cover_rejects_non_http_url(monkeypatch):
    _forbid_pool(monkeypatch)

    for bad in ("ftp://cdn/x.png", "javascript:alert(1)", "not-a-url"):
        with pytest.raises(ServiceError) as err:
            await art_service.set_sgdb_cover(42, bad)
        assert err.value.status_code == 400
        assert err.value.detail == "url must be empty (reset) or an http(s) URL"


async def test_set_sgdb_cover_allows_empty_reset(monkeypatch):
    _patch_pool(monkeypatch)
    calls = []

    async def fake_set(conn, platform_game_id, cover_url):
        calls.append((platform_game_id, cover_url))

    monkeypatch.setattr(art_db, "set_sgdb_cover", fake_set)

    await art_service.set_sgdb_cover(42, "")  # reset stays allowed

    assert calls == [(42, "")]
