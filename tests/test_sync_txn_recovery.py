"""A failed account sync must not take the rest of the run down with it.

Recording a sync failure used to happen on the very connection that had just
failed: a platform worker raising a psycopg error leaves its transaction
aborted, so every statement meant to store the error raised
InFailedSqlTransaction instead, and *that* exception escaped
``SyncService.sync_one_account``. The visible result was a sync that failed silently (no
status "error", no last_error, no sync_runs row), a run that skipped every
account after the broken one, and ``progress_for()["running"]`` left on True —
the UI showed "syncing" until the process restarted.

These are DB-backed tests: the recovery is a transaction-state property, so it
only means anything against a real Postgres.

Every credential below is a throwaway stub.
"""

import pytest

from app import auth, sync
from app.db.repositories.accounts import upsert_account
from app.db.repositories.users import create_user
from app.platforms.base import SyncResult, SyncedGame
from app.sync import SyncService
from tests.conftest import requires_db

pytestmark = requires_db

# A table that does not exist. Selecting from it is the cheapest way to raise a
# real psycopg error, and — unlike a hand-rolled exception — it aborts the
# transaction the worker was handed, which is the whole point here.
_MISSING_TABLE = "stub_missing_sync_table"

# Stub only: it exists to prove a stored error message cannot carry it.
_STUB_EA_KEY = "STUBEAKEY0123456789"


class _BrokenWorker:
    """A platform worker whose sync dies on a database error."""

    KEY = "ea"
    SYNC_MAINTENANCE = ()

    async def external_id_for(self, account):
        return account["external_id"]

    async def fetch(self, account, known, progress):
        # fetch() never touches the database (#102): this value reaches
        # persist_sync_result's INSERT on the connection run_platform_sync was
        # handed, where Postgres rejects it as a real psycopg error and aborts
        # the transaction — the failure shape this test guards.
        return SyncResult(games=[
            SyncedGame(
                platform_app_id="stub-broken", name="Stub Broken",
                total_achievements=_MISSING_TABLE,
            ),
        ])


class _HealthyWorker:
    """A platform worker that syncs without touching anything."""

    KEY = "gog"
    SYNC_MAINTENANCE = ()

    async def external_id_for(self, account):
        return account["external_id"]

    async def fetch(self, account, known, progress):
        return SyncResult(games=[])


@pytest.fixture
def sync_service():
    """A fresh SyncService per test — its on_finished list starts empty, so no
    enrichment jobs are kicked and nothing needs stubbing off the database."""
    return SyncService()


@pytest.fixture
async def stub_accounts(db_conn):
    """One account whose platform blows up, then one that syncs fine."""
    user = await create_user(
        db_conn, "stub-sync-user", auth.hash_password("stubpassword1")
    )
    # "ea" sorts before "gog" in list_all_accounts()'s ORDER BY platform, id, so
    # the broken account really is synced first: "the next account still
    # synced" cannot pass by accident.
    broken = await upsert_account(
        db_conn, user["id"], "ea", "stub-ea", {"api_key": _STUB_EA_KEY}
    )
    healthy = await upsert_account(db_conn, user["id"], "gog", "stub-gog", {})
    await db_conn.commit()
    return broken, healthy


async def _account(conn, account_id: int) -> dict:
    cur = await conn.execute(
        "SELECT status, last_error, last_synced_at FROM linked_accounts WHERE id = %s",
        (account_id,),
    )
    return await cur.fetchone()


async def _sync_runs(conn, account_id: int) -> list[dict]:
    cur = await conn.execute(
        "SELECT status, detail, started_at, finished_at FROM sync_runs "
        "WHERE linked_account_id = %s ORDER BY id",
        (account_id,),
    )
    return await cur.fetchall()


async def test_worker_db_error_is_recorded_and_the_next_account_still_syncs(
    db_conn, stub_accounts, monkeypatch, sync_service
):
    broken_id, healthy_id = stub_accounts

    monkeypatch.setattr(sync, "PLATFORMS", {"ea": _BrokenWorker, "gog": _HealthyWorker})

    await sync_service.run()

    # The broken account owns its error: status, reason, and one finished run.
    broken = await _account(db_conn, broken_id)
    assert broken["status"] == "error"
    assert _MISSING_TABLE in (broken["last_error"] or "")

    broken_runs = await _sync_runs(db_conn, broken_id)
    assert len(broken_runs) == 1, "a rolled-back attempt must still leave exactly one run row"
    assert broken_runs[0]["status"] == "error"
    assert broken_runs[0]["started_at"] is not None
    assert broken_runs[0]["finished_at"] is not None
    assert _MISSING_TABLE in (broken_runs[0]["detail"] or "")
    # last_error is the truncated form of the same message, and neither may
    # carry the account's stub credential into the database.
    assert broken["last_error"] == broken_runs[0]["detail"][:500]
    assert _STUB_EA_KEY not in broken["last_error"]

    # The account after it synced normally: the run kept going.
    healthy = await _account(db_conn, healthy_id)
    assert healthy["status"] == "connected"
    assert healthy["last_error"] is None
    assert healthy["last_synced_at"] is not None
    assert [run["status"] for run in await _sync_runs(db_conn, healthy_id)] == ["ok"]

    # Both accounts are visible in the progress feed, keyed by account rather
    # than by platform, and the run is over.
    progress = sync_service.progress_for({"id": 1, "is_admin": True})
    assert progress["accounts"][str(broken_id)]["status"] == "error"
    assert _MISSING_TABLE in progress["accounts"][str(broken_id)]["error"]
    assert progress["accounts"][str(healthy_id)]["status"] == "done"
    assert progress["running"] is False


async def test_a_failing_error_recording_does_not_skip_the_next_account(
    db_conn, stub_accounts, monkeypatch, sync_service
):
    """Storing the failure can fail too (a dead database, say) — go on regardless."""
    broken_id, healthy_id = stub_accounts

    async def _boom(pool, account, plat, msg):
        raise RuntimeError("stub failure-recording failure")

    monkeypatch.setattr(sync_service, "_record_sync_failure", _boom)
    monkeypatch.setattr(sync, "PLATFORMS", {"ea": _BrokenWorker, "gog": _HealthyWorker})

    await sync_service.run()

    # Nothing of the broken attempt survived its rollback: the account keeps
    # the status it was seeded with instead of a half-written "error".
    assert (await _account(db_conn, broken_id))["status"] == "connected"

    # ...and the account after it still synced, on a pooled connection that the
    # aborted transaction did not leave poisoned.
    assert (await _account(db_conn, healthy_id))["status"] == "connected"
    assert [run["status"] for run in await _sync_runs(db_conn, healthy_id)] == ["ok"]
    assert sync_service.progress_for({"id": 1, "is_admin": True})["running"] is False


async def test_running_flag_clears_when_listing_accounts_fails(db_conn, monkeypatch, sync_service):
    """An early failure used to leave the UI showing "syncing" forever."""
    running_during_failure = {}

    async def _boom(conn):
        running_during_failure["value"] = sync_service.progress_for({"id": 1, "is_admin": True})["running"]
        raise RuntimeError("stub account listing failure")

    monkeypatch.setattr(sync, "list_all_accounts", _boom)

    with pytest.raises(RuntimeError, match="stub account listing failure"):
        await sync_service.run()

    assert running_during_failure["value"] is True, "the run must have been marked running"
    assert sync_service.progress_for({"id": 1, "is_admin": True})["running"] is False


async def test_running_flag_clears_when_the_360_repair_fails(db_conn, monkeypatch, sync_service):
    """The post-sync repair runs inside the same flag; it must not strand it."""
    running_during_failure = {}

    async def _boom(conn):
        running_during_failure["value"] = sync_service.progress_for({"id": 1, "is_admin": True})["running"]
        raise RuntimeError("stub 360 repair failure")

    monkeypatch.setattr(sync, "repair_wrongly_locked_xbox_360_achievements", _boom)

    with pytest.raises(RuntimeError, match="stub 360 repair failure"):
        await sync_service.run()

    assert running_during_failure["value"] is True, "the run must have been marked running"
    assert sync_service.progress_for({"id": 1, "is_admin": True})["running"] is False
