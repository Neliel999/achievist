"""DB-free unit tests for the admin enrichment service (app/services/admin.py).

The service owns the HowLongToBeat/SteamGridDB lookups, the refresh trigger
orchestration and the manual art writes behind app/routers/admin.py. These
tests monkeypatch the HTTP client factory, the DB functions, kick_job and
howlongtobeatpy where they are defined and assert the shaped payloads, error
mapping and call arguments (no HTTP, no Postgres, no spawned jobs).
"""

from functools import partial
from types import SimpleNamespace

import httpx
import pytest

from app import config
from app import http as http_mod
from app import jobs as jobs_mod
from app.db.repositories import admin as admin_db
from app.db.repositories import art as art_db
from app.services import ServiceError
from app.services import admin as admin_service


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

    monkeypatch.setattr(admin_service, "get_pool", _get_pool)


def _forbid_pool(monkeypatch):
    async def _boom():
        raise AssertionError("pool should not be opened before validation/config checks")

    monkeypatch.setattr(admin_service, "get_pool", _boom)


def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro


def _fake_hltb(results=(), error=None):
    class _FakeHLTB:
        def __init__(self, *_args, **_kwargs):
            pass

        async def async_search(self, _query):
            if error is not None:
                raise error
            return list(results)

    return _FakeHLTB


# ── hltb_test ────────────────────────────────────────────────────────────────

async def test_hltb_test_returns_best_match(monkeypatch):
    monkeypatch.setattr(
        "howlongtobeatpy.HowLongToBeat",
        _fake_hltb([
            SimpleNamespace(
                game_name="Halo 3: ODST", similarity=0.5,
                main_story=6.0, main_extra=10.0, completionist=15.0,
            ),
            SimpleNamespace(
                game_name="Halo 3", similarity=0.97,
                main_story=8.0, main_extra=12.5, completionist=21.5,
            ),
        ]),
    )

    result = await admin_service.hltb_test("Halo 3® (Xbox 360)")

    assert result == {
        "name": "Halo 3® (Xbox 360)",
        "searched": "Halo 3",
        "matched": "Halo 3",
        "similarity": 0.97,
        "main_story": 8.0,
        "main_extra": 12.5,
        "completionist": 21.5,
    }


async def test_hltb_test_no_results_is_404(monkeypatch):
    monkeypatch.setattr("howlongtobeatpy.HowLongToBeat", _fake_hltb([]))

    with pytest.raises(ServiceError) as err:
        await admin_service.hltb_test("Nonexistent© (PC)")

    assert err.value.status_code == 404
    assert err.value.detail == "no results for 'Nonexistent© (PC)' (searched 'Nonexistent')"


async def test_hltb_test_upstream_failure_is_502(monkeypatch):
    monkeypatch.setattr(
        "howlongtobeatpy.HowLongToBeat",
        _fake_hltb(error=RuntimeError("hltb upstream exploded")),
    )

    with pytest.raises(ServiceError) as err:
        await admin_service.hltb_test("Halo 3")

    assert err.value.status_code == 502
    assert err.value.detail == "hltb upstream exploded"


# ── sgdb_search ──────────────────────────────────────────────────────────────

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


def _patch_sgdb_client(monkeypatch):
    monkeypatch.setattr(
        http_mod,
        "make_client",
        lambda **_kw: httpx.AsyncClient(transport=httpx.MockTransport(_sgdb_handler)),
    )


async def test_sgdb_search_numeric_id_fetches_art_directly(monkeypatch):
    monkeypatch.setattr(config, "SGDB_API_KEY", "test-key")
    _patch_sgdb_client(monkeypatch)

    result = await admin_service.sgdb_search(" 7 ")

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

    result = await admin_service.sgdb_search("halo")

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
        await admin_service.sgdb_search("halo")

    assert err.value.status_code == 500
    assert err.value.detail == "SGDB not configured"


# ── set_sgdb_cover / set_game_art ─────────────────────────────────────────────

async def test_set_sgdb_cover_writes_cover_url(monkeypatch):
    _patch_pool(monkeypatch)
    calls = []

    async def fake_set(conn, platform_game_id, cover_url):
        calls.append((platform_game_id, cover_url))

    monkeypatch.setattr(art_db, "set_sgdb_cover", fake_set)

    await admin_service.set_sgdb_cover(42, "https://cdn/cover.png")

    assert calls == [(42, "https://cdn/cover.png")]


async def test_set_game_art_unknown_field_is_400(monkeypatch):
    _forbid_pool(monkeypatch)

    with pytest.raises(ServiceError) as err:
        await admin_service.set_game_art(1, "wallpaper", "https://cdn/x.png")

    assert err.value.status_code == 400
    assert err.value.detail == "field must be 'cover', 'portrait' or 'icon'"


async def test_set_game_art_non_http_url_is_400(monkeypatch):
    _forbid_pool(monkeypatch)

    with pytest.raises(ServiceError) as err:
        await admin_service.set_game_art(1, "icon", "ftp://cdn/x.png")

    assert err.value.status_code == 400
    assert err.value.detail == "url must be empty (reset) or an http(s) URL"


async def test_set_game_art_unknown_game_is_404(monkeypatch):
    _patch_pool(monkeypatch)
    monkeypatch.setattr(art_db, "set_game_art", returning(None))

    with pytest.raises(ServiceError) as err:
        await admin_service.set_game_art(999, "icon", "https://cdn/x.png")

    assert err.value.status_code == 404
    assert err.value.detail == "game not found"


async def test_set_game_art_updates_override(monkeypatch):
    _patch_pool(monkeypatch)
    calls = []

    async def fake_set(conn, platform_game_id, field, url):
        calls.append((platform_game_id, field, url))
        return platform_game_id

    monkeypatch.setattr(art_db, "set_game_art", fake_set)

    await admin_service.set_game_art(5, "portrait", "https://cdn/p.png")

    assert calls == [(5, "portrait", "https://cdn/p.png")]


# ── refresh triggers ─────────────────────────────────────────────────────────

async def test_refresh_exophase_clears_and_kicks_job(monkeypatch):
    _patch_pool(monkeypatch)
    cleared = []
    kicked = []

    async def fake_clear(conn):
        cleared.append(conn)

    monkeypatch.setattr(admin_db, "clear_exophase_icons", fake_clear)
    monkeypatch.setattr(jobs_mod, "kick_job", lambda name, job: kicked.append((name, job)))

    await admin_service.refresh_exophase()

    assert len(cleared) == 1
    assert kicked == [("exophase_360_icons", jobs_mod.enrich_exophase_360_icons)]


async def test_refresh_hltb_clears_and_kicks_job(monkeypatch):
    _patch_pool(monkeypatch)
    cleared = []
    kicked = []

    async def fake_clear(conn):
        cleared.append(conn)

    monkeypatch.setattr(admin_db, "clear_hltb", fake_clear)
    monkeypatch.setattr(jobs_mod, "kick_job", lambda name, job: kicked.append((name, job)))

    await admin_service.refresh_hltb()

    assert len(cleared) == 1
    assert kicked == [("hltb", jobs_mod.enrich_hltb)]


async def test_refresh_igdb_resets_platform_and_kicks_retry(monkeypatch):
    _patch_pool(monkeypatch)
    reset = []
    kicked = []

    async def fake_reset(conn, platform):
        reset.append(platform)

    monkeypatch.setattr(admin_db, "reset_failed_igdb_ids", fake_reset)
    monkeypatch.setattr(jobs_mod, "kick_job", lambda name, job: kicked.append((name, job)))

    await admin_service.refresh_igdb("xbox")

    assert reset == ["xbox"]
    assert len(kicked) == 1
    name, job = kicked[0]
    assert name == "igdb"
    assert isinstance(job, partial)
    assert job.func is jobs_mod.enrich_igdb
    assert job.keywords == {"retry_failed": True}


async def test_refresh_igdb_without_platform_skips_reset(monkeypatch):
    _patch_pool(monkeypatch)
    kicked = []

    async def boom(*_a):
        raise AssertionError("reset should not run without a platform")

    monkeypatch.setattr(admin_db, "reset_failed_igdb_ids", boom)
    monkeypatch.setattr(jobs_mod, "kick_job", lambda name, job: kicked.append((name, job)))

    await admin_service.refresh_igdb(None)

    assert len(kicked) == 1
    assert kicked[0][0] == "igdb"


@pytest.mark.parametrize("force", [False, True])
async def test_refresh_sgdb_kicks_with_force(monkeypatch, force):
    _patch_pool(monkeypatch)
    kicked = []
    monkeypatch.setattr(jobs_mod, "kick_job", lambda name, job: kicked.append((name, job)))

    await admin_service.refresh_sgdb(force)

    assert len(kicked) == 1
    name, job = kicked[0]
    assert name == "sgdb"
    assert isinstance(job, partial)
    assert job.func is jobs_mod.enrich_sgdb
    assert job.keywords == {"retry_failed": True, "force": force}
