"""DB-free unit tests for the admin enrichment service (app/services/admin.py).

The service owns the HowLongToBeat lookup and the refresh-trigger
orchestration behind app/routers/admin.py's admin-only routes. These tests
monkeypatch howlongtobeatpy, the DB functions and kick_job where they are
defined and assert the shaped payloads, error mapping and kick arguments
(no HTTP, no Postgres, no spawned jobs). The user-level art routes have their
own service and tests (app/services/art.py, tests/test_services_art.py).
"""

from functools import partial
from types import SimpleNamespace

import pytest

from app import jobs as jobs_mod
from app.db.repositories import admin as admin_db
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
