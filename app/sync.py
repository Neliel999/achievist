"""Account sync: the sync run itself, its in-memory progress, and the
newly-unlocked-achievement feed the frontend polls and toasts.

Deliberately FastAPI-free — the routes that read this state live in
app/routers/ops.py and receive the one SyncService instance through
Depends(get_sync_service) (app/deps.py); the composition root (app/main.py)
creates it and stores it on app.state. All mutable state lives on that
instance rather than in module globals, so tests construct a SyncService
directly instead of patching module state. The objects the service hands
out (progress entries, unlock events) are only ever mutated in place,
never rebound, so a reader that holds one always sees the live state.

This module never imports app.jobs: the post-run enrichment kick reaches
jobs through the service's on_finished callback list, which jobs.register()
subscribes to — that import was the sync*jobs cycle.
"""

import asyncio
import logging

from collections.abc import Callable, Iterable
from datetime import datetime, timezone

from app.db import get_pool
from app.db.repositories.accounts import (
    delete_other_accounts_for_platform,
    finish_sync_run,
    list_all_accounts,
    set_account_credentials,
    set_account_status,
    start_sync_run,
    upsert_linked_account,
)
from app.db.repositories.achievements import unlocks_since
from app.db.repositories.repair import (
    repair_legacy_gog_exophase_rows,
    repair_wrongly_locked_xbox_360_achievements,
)
from app.db.repositories.sync import build_fetch_known, persist_sync_result
from app.platforms import PLATFORMS
from app.platforms.base import SYNC_MAINTENANCE_ACTIONS, Platform, ProgressReporter
from app.redact import scrub

log = logging.getLogger(__name__)


# Cap of the in-memory unlock-event feed below. Losing old entries on
# restart is fine — this is a live notification feed, not a record of
# truth (that's user_achievements).
UNLOCK_EVENTS_MAX = 300


async def run_platform_sync(platform: "Platform", account: dict, conn, progress: dict | None = None) -> None:
    """One account's platform sync, end to end (issue #102's final shape).

    Resolves the linked-account identity, runs the platform's declared
    SYNC_MAINTENANCE actions, builds the DB-known state, calls fetch() and
    persists the SyncResult through the repositories — all inside the
    caller's transaction (the sync service's). This is the successor of the
    transitional Platform.sync adapter, which every platform used while the
    #102 migration was in flight; the repositories are imported at module
    level so tests can monkeypatch this module's names, like they do for
    the sync bookkeeping below.
    """
    maintenance = platform.SYNC_MAINTENANCE
    unknown = set(maintenance) - SYNC_MAINTENANCE_ACTIONS
    if unknown:
        raise ValueError(
            f"{type(platform).__name__}.SYNC_MAINTENANCE has unknown action(s) "
            f"{sorted(unknown)}; known actions: {sorted(SYNC_MAINTENANCE_ACTIONS)}"
        )

    external_id = await platform.external_id_for(account)
    linked_id = await upsert_linked_account(conn, account["user_id"], platform.KEY, external_id)
    # Maintenance actions, in the order the pre-#102 platform bodies ran them
    # (gog: account cleanup then legacy repair). Everything below shares the
    # caller's transaction, so placement within it cannot change the outcome.
    if "replace_other_accounts" in maintenance:
        await delete_other_accounts_for_platform(conn, account["user_id"], platform.KEY, external_id)
    if "repair_legacy_gog_rows" in maintenance:
        await repair_legacy_gog_exophase_rows(conn, linked_id)
    known = await build_fetch_known(conn, platform.KEY, linked_id)
    result = await platform.fetch(account, known, ProgressReporter(progress))
    if result.credentials and account.get("id"):
        await set_account_credentials(conn, account["id"], result.credentials)
    await persist_sync_result(
        conn, platform.KEY, linked_id, result,
        dedupe="dedupe_achievements" in maintenance,
    )


class SyncService:
    """Owns the sync lock, the progress tracker and the unlock-event feed.

    One instance per application, created at the composition root and stored
    on app.state; routes receive it via Depends(get_sync_service). Tests
    construct their own directly — no module-level state is involved.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        # In-memory sync progress tracker. Entries are keyed per ACCOUNT, not
        # per platform: a household install can have several Steam/GOG/Xbox
        # accounts, and keying by platform let each one overwrite the previous
        # one's entry — its error along with it.
        self._progress: dict = {
            "running": False,
            "started_at": None,
            # account key -> {account_id, platform, display_name, user_id, status,
            #                 games_seen, achievements_synced, error}
            "accounts": {},
        }
        # In-memory feed of newly-unlocked achievements, for the frontend to
        # poll and toast. Capped ring buffer (UNLOCK_EVENTS_MAX).
        self._unlock_events: list[dict] = []
        # Hooks fired once a run finishes. jobs.register() appends its
        # kick_enrichment here, so sync never needs to import jobs.
        self.on_finished: list[Callable[[], None]] = []

    def is_running(self) -> bool:
        """Whether a sync run currently holds the lock."""
        return self._lock.locked()

    def progress_for(self, user: dict) -> dict:
        """The live progress view for `user`.

        Scoped per-user: each account entry carries that account's error
        string, so serving the whole mapping would show one household member
        another's sync failures. Admin sees every account (they own the
        install-wide view). running/started_at stay global — they describe
        the run itself, which covers every enabled account whoever
        triggered it.
        """
        accounts = self._progress["accounts"]
        if not user.get("is_admin"):
            accounts = {
                key: entry for key, entry in accounts.items()
                if entry.get("user_id") == user["id"]
            }
        return {
            "running": self._progress["running"],
            "started_at": self._progress["started_at"],
            "accounts": accounts,
        }

    def events_for(self, user_ids: Iterable) -> list[dict]:
        """The live unlock events belonging to any of `user_ids`."""
        ids = set(user_ids)
        return [e for e in self._unlock_events if e["user_id"] in ids]

    def record_unlock_events(self, rows: list[dict], user_id: int) -> None:
        """Append freshly-unlocked rows to the ring buffer (capped)."""
        for r in rows:
            self._unlock_events.append({
                "user_id": user_id,
                "unlocked_at": r["unlocked_at"].isoformat(),
                "game_name": r["game_name"],
                "platform": r["platform"],
                "platform_game_id": r["platform_game_id"],
                "achievement_name": r["achievement_name"],
                "icon_url": r["icon_url"],
                "points": r["points"],
            })
        if len(self._unlock_events) > UNLOCK_EVENTS_MAX:
            del self._unlock_events[: len(self._unlock_events) - UNLOCK_EVENTS_MAX]

    @staticmethod
    def progress_key(account: dict) -> str:
        """The progress entry's key: the account's id, one entry per account.

        Falling back to platform:external_id only covers an account row that has no
        id yet — every row list_all_accounts() returns carries one.
        """
        if account.get("id"):
            return str(account["id"])
        return f"{account.get('platform')}:{account.get('external_id')}"

    # httpx's error strings embed the request URL, and several platforms put their
    # secret in that URL's query string (Steam: ?key=<api key>, RetroAchievements:
    # ?y=<key>). A failed sync would otherwise write the secret into the progress
    # feed served to every signed-in user, into linked_accounts.last_error, into
    # sync_runs.detail (which travels in database dumps), and into the logs.
    # app/redact.py is the single choke point that redacts it — primarily
    # VALUE-based (the account's own secrets), with credential-looking parameter
    # names as the fallback for values we do not know.

    @staticmethod
    def _error_message(exc: BaseException, account: dict) -> str:
        """The recorded reason for a failed account sync, safe to persist and log.

        Some exceptions (httpx timeouts/connect errors, bare asyncio.TimeoutError)
        stringify to "" — fall back to the exception's type name so the UI always
        shows *something* instead of a silent blank error. Either way the text must
        never carry a credential to the sinks below (progress feed, last_error,
        sync_runs.detail) or the logs: redact the account's own secret values first,
        since parameter naming is not reliable (RetroAchievements sends its key as
        "y=") and httpx embeds the whole request URL in its message.
        """
        creds = account.get("credentials") or {}
        msg = str(exc) or type(exc).__name__
        # The shared choke point in app/redact.py (value-based first, then
        # field-shaped names) — not a local copy of the rules.
        return scrub(msg, *[v for v in creds.values() if isinstance(v, str)])

    async def _record_sync_failure(self, pool, account: dict, plat: str, msg: str) -> None:
        """Persist a failed sync on a connection the failure never touched.

        A worker that dies on a psycopg error leaves the transaction it was handed
        aborted, and every statement after it — including the ones that would store
        the error — raises InFailedSqlTransaction. That used to take the whole run
        down: no last_error, no sync_runs row, every remaining account skipped.
        The failed attempt's own ``pool.connection()`` block has already rolled
        that poisoned transaction back on the way out (which also removed the
        sync_runs row it opened before the worker ran), so the failure is written
        here, in its own transaction, and the run row is opened fresh with the real
        status instead of closing a row that no longer exists.
        """
        async with pool.connection() as conn:
            run_id = await start_sync_run(conn, plat, account.get("id"))
            if account.get("id"):
                await set_account_status(conn, account["id"], "error", msg[:500])
            if run_id:
                await finish_sync_run(conn, run_id, "error", msg)

    async def sync_one_account(self, pool, account: dict) -> None:
        """Sync a single connected account, recording status + sync_run rows.

        The attempt itself runs in one transaction that is closed before any error
        bookkeeping happens: when the worker raises, psycopg rolls it back on the
        way out of the ``pool.connection()`` block, so the error state is written
        afterwards by _record_sync_failure on a connection that cannot be poisoned
        by the failure (see its docstring).
        """
        platform_cls = PLATFORMS.get(account["platform"])
        if not platform_cls:
            return
        plat = account["platform"]
        log.info("Syncing %s / %s", plat, account["external_id"])
        progress = {
            "account_id": account.get("id"),
            "platform": plat,
            "display_name": account.get("display_name"),
            "user_id": account.get("user_id"),
            "status": "running",
            "games_seen": 0,
            "achievements_synced": 0,
            "error": None,
        }
        self._progress["accounts"][self.progress_key(account)] = progress
        try:
            async with pool.connection() as conn:
                run_id = await start_sync_run(conn, plat, account.get("id"))
                worker = platform_cls()
                await run_platform_sync(worker, account, conn, progress)
                if run_id:
                    await finish_sync_run(conn, run_id)
                # Only look for "new" unlocks if this account has synced
                # successfully before — on a brand-new account's first sync,
                # everything just synced in is historical backlog, not new.
                prev_synced_at = account.get("last_synced_at")
                if account.get("id") and prev_synced_at:
                    try:
                        new_rows = await unlocks_since(conn, account["id"], prev_synced_at)
                        self.record_unlock_events(new_rows, account["user_id"])
                    except Exception:
                        log.exception("Failed to collect new-unlock events for %s", plat)
                if account.get("id"):
                    await set_account_status(conn, account["id"], "connected")
            progress["status"] = "done"
            log.info("Sync done: %s", plat)
        except Exception as exc:
            msg = self._error_message(exc, account)
            # log.error, not log.exception: the traceback would re-embed the
            # request URL (credential included) in the container logs.
            log.error("Sync failed for %s: %s", plat, msg)
            progress["status"] = "error"
            progress["error"] = msg
            await self._record_sync_failure(pool, account, plat, msg)

    async def run(self, account_id: int | None = None, user_id: int | None = None) -> None:
        """
        Syncs every enabled account by default (the scheduled background job).
        Pass user_id to scope a run to one logged-in user's own accounts (the
        manual "Sync" button), or account_id for a single account.
        """
        if self._lock.locked():
            log.info("Sync already running, skipping")
            return
        async with self._lock:
            self._progress["running"] = True
            self._progress["started_at"] = datetime.now(timezone.utc).isoformat()
            self._progress["accounts"] = {}

            try:
                pool = await get_pool()
                async with pool.connection() as conn:
                    accounts = await list_all_accounts(conn)
                accounts = [a for a in accounts if a.get("enabled", True)]
                if user_id is not None:
                    accounts = [a for a in accounts if a["user_id"] == user_id]
                if account_id is not None:
                    accounts = [a for a in accounts if a["id"] == account_id]

                for account in accounts:
                    try:
                        await self.sync_one_account(pool, account)
                    except Exception as exc:
                        # sync_one_account records its own failures; arriving here
                        # means even that recording failed (a dead database, say).
                        # Swallow it and keep going: one broken account must never
                        # skip the accounts after it, which is exactly how a single
                        # poisoned transaction used to lose a whole scheduled run.
                        log.error(
                            "Sync of %s / %s aborted, continuing with the next account: %s",
                            account.get("platform"),
                            account.get("external_id"),
                            self._error_message(exc, account),
                        )

                # Runs here (after a sync has had the chance to populate
                # platform_games.is_360) rather than at boot, since it can only act
                # safely on titles confirmed as legacy 360 — see the function's
                # docstring for why "locked, numeric id, no date" alone isn't
                # enough signal on its own.
                async with pool.connection() as conn:
                    restored = await repair_wrongly_locked_xbox_360_achievements(conn)
                    await conn.commit()
                if restored:
                    log.info("Xbox 360 achievement repair: restored %d wrongly-locked achievement(s)", restored)
            finally:
                # GET /api/sync/progress serves this flag to the UI, and only a
                # completed run used to clear it: an exception from listing the
                # accounts or from the 360 repair skipped the assignment and left
                # the app showing "syncing" until some later run happened to
                # finish.
                self._progress["running"] = False

            # Post-run hooks — the enrichment kick lives here now
            # (jobs.register() subscribes it), not behind a jobs import:
            # per-job locks inside skip anything already running.
            for callback in self.on_finished:
                callback()
