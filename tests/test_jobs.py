"""app/jobs.py job registration: the periodic set is inspectable off the clock.

schedule_jobs() is split out of register_jobs() precisely so the schedule can be
verified without starting a timer or touching the database: a fresh, unstarted
AsyncIOScheduler collects the three jobs as pending, which is all this needs.
"""

import asyncio
import logging

from datetime import timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import backup, config, jobs
from app.sync import SyncService


def _by_func(scheduler: AsyncIOScheduler) -> dict:
    return {job.func: job for job in scheduler.get_jobs()}


def test_schedule_jobs_registers_the_periodic_set():
    scheduler = AsyncIOScheduler()  # fresh and deliberately NOT started
    sync_service = SyncService()  # the injected service, not a module global
    jobs.schedule_jobs(scheduler, sync_service)

    scheduled = _by_func(scheduler)
    assert len(scheduled) == 3, f"expected 3 jobs, got {sorted(f.__name__ for f in scheduled)}"
    assert set(scheduled) == {
        jobs._purge_expired_sessions,
        sync_service.run,
        backup.create_backup_safe,
    }

    assert scheduled[jobs._purge_expired_sessions].trigger.interval == timedelta(hours=24)
    assert scheduled[sync_service.run].trigger.interval == timedelta(hours=config.SYNC_INTERVAL_HOURS)
    assert scheduled[backup.create_backup_safe].trigger.interval == timedelta(
        hours=config.BACKUP_INTERVAL_HOURS
    )

    assert not scheduler.running, "schedule_jobs must not start the scheduler"


def test_register_subscribes_kick_enrichment_to_the_service():
    """jobs.register() is how sync's post-run hook reaches the enrichment kick
    without sync importing jobs (the cycle this breaks)."""
    sync_service = SyncService()
    assert sync_service.on_finished == []
    jobs.register(sync_service)
    assert sync_service.on_finished == [jobs.kick_enrichment]


# ── Task supervisor: spawn() and kick_enrichment() ───────────────────────────


async def test_kick_enrichment_twice_concurrently_runs_each_job_once(monkeypatch):
    """Two kicks while the first round is still running must not duplicate work."""
    names = list(jobs._ENRICHMENT_JOBS)
    runs = {name: 0 for name in names}
    started = {name: asyncio.Event() for name in names}
    release = asyncio.Event()

    def make_body(name: str):
        async def body() -> None:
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
