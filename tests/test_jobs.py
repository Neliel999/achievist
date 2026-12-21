"""app/jobs.py job registration: the periodic set is inspectable off the clock.

schedule_jobs() is split out of register_jobs() precisely so the schedule can be
verified without starting a timer or touching the database: a fresh, unstarted
AsyncIOScheduler collects the three jobs as pending, which is all this needs.
"""

import asyncio
import logging

from datetime import timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

import functools

import httpx

from app import backup, config, jobs
from app.db import _fetchrow
from app.db.achievements import upsert_achievement
from app.db.games import upsert_platform_game
from app.sync import run_sync
from tests.conftest import mock_client_factory, requires_db


def _by_func(scheduler: AsyncIOScheduler) -> dict:
    # unwrap partials (run_sync is scheduled as partial(run_sync, client_factory=...))
    return {(job.func.func if isinstance(job.func, functools.partial) else job.func): job for job in scheduler.get_jobs()}


def test_schedule_jobs_registers_the_periodic_set():
    scheduler = AsyncIOScheduler()  # fresh and deliberately NOT started
    jobs.schedule_jobs(scheduler)

    scheduled = _by_func(scheduler)
    assert len(scheduled) == 3, f"expected 3 jobs, got {sorted(f.__name__ for f in scheduled)}"
    assert set(scheduled) == {
        jobs._purge_expired_sessions,
        run_sync,
        backup.create_backup_safe,
    }

    assert scheduled[jobs._purge_expired_sessions].trigger.interval == timedelta(hours=24)
    assert scheduled[run_sync].trigger.interval == timedelta(hours=config.SYNC_INTERVAL_HOURS)
    assert scheduled[backup.create_backup_safe].trigger.interval == timedelta(
        hours=config.BACKUP_INTERVAL_HOURS
    )

    assert not scheduler.running, "schedule_jobs must not start the scheduler"


# ── Task supervisor: spawn() and kick_enrichment() ───────────────────────────


async def test_kick_enrichment_twice_concurrently_runs_each_job_once(monkeypatch):
    """Two kicks while the first round is still running must not duplicate work."""
    names = list(jobs._ENRICHMENT_JOBS)
    runs = {name: 0 for name in names}
    started = {name: asyncio.Event() for name in names}
    release = asyncio.Event()

    def make_body(name: str):
        async def body(**_kw) -> None:  # kick_enrichment passes client_factory=
            runs[name] += 1
            started[name].set()
            await release.wait()

        return body

    monkeypatch.setattr(jobs, "_ENRICHMENT_JOBS", {name: make_body(name) for name in names})
    monkeypatch.setattr(jobs, "_enrichment_locks", {name: asyncio.Lock() for name in names})

    jobs.kick_enrichment()
    jobs.kick_enrichment()

    # The first kick's bodies now hold their job locks and are blocked on
    # release; the second kick's guards have seen the locked locks and skipped.
    await asyncio.gather(*(event.wait() for event in started.values()))
    await asyncio.sleep(0)
    release.set()
    if jobs._tasks:
        await asyncio.gather(*list(jobs._tasks))

    assert runs == {name: 1 for name in names}


async def test_spawn_logs_exception_and_drops_task_reference(caplog):
    async def boom() -> None:
        raise RuntimeError("kaboom")

    with caplog.at_level(logging.ERROR, logger="app.jobs"):
        task = jobs.spawn(boom(), name="test:boom")
        assert task in jobs._tasks
        await asyncio.wait({task})
        await asyncio.sleep(0)  # let the done callback run

    assert task.done()
    assert task not in jobs._tasks
    assert "test:boom" in caplog.text
    assert "kaboom" in caplog.text
    assert any(
        record.exc_info and isinstance(record.exc_info[1], RuntimeError)
        for record in caplog.records
    )


@requires_db
async def test_exophase_icon_enrichment_writes_icons_via_the_injected_factory(db_conn, monkeypatch):
    """End-to-end guard for the enrichment body: seed one Xbox achievement with
    a NULL icon, run the job against a MockTransport factory, assert the icon
    lands in the DB. (A dedent regression once left this body unreachable.)"""
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "123")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "tok")
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)

    pg_id = await upsert_platform_game(db_conn, "xbox", "halo-3-xbox-360", "Halo 3", None, 1)
    await upsert_achievement(db_conn, pg_id, "a1", "First Blood", "", None, 10, None)
    await db_conn.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/public/player/123/games" in url:
            return httpx.Response(200, json={"games": [
                {"master_id": 777, "master_playerid": 999, "meta": {"title": "Halo 3", "platforms": [{"slug": "xbox-360"}]}},
            ]})
        if "/public/player/999/game/777/earned" in url:
            return httpx.Response(200, json={"success": True, "list": [
                {"slug": "first-blood", "timestamp": 100, "icons": {"m": "/a.png"}},
            ]})
        raise AssertionError(f"unexpected request: {url}")

    factory, seen = mock_client_factory(handler)
    await jobs._enrich_exophase_360_icons(client_factory=factory)

    row = await _fetchrow(db_conn, "SELECT icon_url FROM achievements WHERE name = 'First Blood'")
    assert row["icon_url"] == "https://m.exophase.com/a.png"
    assert seen, "the injected factory must have served the enrichment requests"
