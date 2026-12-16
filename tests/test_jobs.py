"""app/jobs.py job registration: the periodic set is inspectable off the clock.

schedule_jobs() is split out of register_jobs() precisely so the schedule can be
verified without starting a timer or touching the database: a fresh, unstarted
AsyncIOScheduler collects the three jobs as pending, which is all this needs.
"""

from datetime import timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import backup, config, jobs
from app.sync import run_sync


def _by_func(scheduler: AsyncIOScheduler) -> dict:
    return {job.func: job for job in scheduler.get_jobs()}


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
