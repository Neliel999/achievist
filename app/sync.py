"""Account sync: the sync run itself, its in-memory progress, and the
newly-unlocked-achievement feed the frontend polls and toasts.

Deliberately FastAPI-free — the routes that read this state live in
app/routers/ops.py and go through the sync_progress() / unlock_events()
accessors below. The objects they hand out are only ever mutated in place,
never rebound, so a reader that holds one always sees the live state.
"""

import asyncio
import logging

from app import jobs
from app.db import get_pool
from app.db.accounts import (
    finish_sync_run,
    list_all_accounts,
    set_account_status,
    start_sync_run,
)
from app.db.achievements import unlocks_since
from app.db.repair import repair_wrongly_locked_xbox_360_achievements
from app.platforms import PLATFORMS
from app.redact import scrub

log = logging.getLogger(__name__)

_sync_lock = asyncio.Lock()

# In-memory sync progress tracker. Entries are keyed per ACCOUNT, not per
# platform: a household install can have several Steam/GOG/Xbox accounts, and
# keying by platform let each one overwrite the previous one's entry — its
# error along with it.
_sync_progress: dict = {
    "running": False,
    "started_at": None,
    # account key -> {account_id, platform, display_name, user_id, status,
    #                 games_seen, achievements_synced, error}
    "accounts": {},
}

# In-memory feed of newly-unlocked achievements, for the frontend to poll and
# toast. Capped ring buffer — losing old entries on restart is fine, this is
# just a live notification feed, not a record of truth (that's user_achievements).
_UNLOCK_EVENTS_MAX = 300
_unlock_events: list[dict] = []


def sync_progress() -> dict:
    """The live sync-progress dict, as mutated in place by run_sync."""
    return _sync_progress


def unlock_events() -> list:
    """The live unlock-event ring buffer, as appended to in place by syncs."""
    return _unlock_events


def _record_unlock_events(rows: list[dict], user_id: int) -> None:
    for r in rows:
        _unlock_events.append({
            "user_id": user_id,
            "unlocked_at": r["unlocked_at"].isoformat(),
            "game_name": r["game_name"],
            "platform": r["platform"],
            "platform_game_id": r["platform_game_id"],
            "achievement_name": r["achievement_name"],
            "icon_url": r["icon_url"],
            "points": r["points"],
        })
    if len(_unlock_events) > _UNLOCK_EVENTS_MAX:
        del _unlock_events[: len(_unlock_events) - _UNLOCK_EVENTS_MAX]


# httpx's error strings embed the request URL, and several platforms put their
# secret in that URL's query string (Steam: ?key=<api key>, RetroAchievements:
# ?y=<key>). A failed sync would otherwise write the secret into the progress
# feed served to every signed-in user, into linked_accounts.last_error, into
# sync_runs.detail (which travels in database dumps), and into the logs.
# app/redact.py is the single choke point that redacts it — primarily
# VALUE-based (the account's own secrets), with credential-looking parameter
# names as the fallback for values we do not know.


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


async def _record_sync_failure(pool, account: dict, plat: str, msg: str) -> None:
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


def _progress_key(account: dict) -> str:
    """The progress entry's key: the account's id, one entry per account.

    Falling back to platform:external_id only covers an account row that has no
    id yet — every row list_all_accounts() returns carries one.
    """
    if account.get("id"):
        return str(account["id"])
    return f"{account.get('platform')}:{account.get('external_id')}"


async def _sync_one_account(pool, account: dict, client_factory=None) -> None:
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
    _sync_progress["accounts"][_progress_key(account)] = progress
    try:
        async with pool.connection() as conn:
            run_id = await start_sync_run(conn, plat, account.get("id"))
            worker = platform_cls(client_factory)
            worker._progress = progress
            await worker.sync(account, conn)
            if run_id:
                await finish_sync_run(conn, run_id)
            # Only look for "new" unlocks if this account has synced
            # successfully before — on a brand-new account's first sync,
            # everything just synced in is historical backlog, not new.
            prev_synced_at = account.get("last_synced_at")
            if account.get("id") and prev_synced_at:
                try:
                    new_rows = await unlocks_since(conn, account["id"], prev_synced_at)
                    _record_unlock_events(new_rows, account["user_id"])
                except Exception:
                    log.exception("Failed to collect new-unlock events for %s", plat)
            if account.get("id"):
                await set_account_status(conn, account["id"], "connected")
        progress["status"] = "done"
        log.info("Sync done: %s", plat)
    except Exception as exc:
        msg = _error_message(exc, account)
        # log.error, not log.exception: the traceback would re-embed the
        # request URL (credential included) in the container logs.
        log.error("Sync failed for %s: %s", plat, msg)
        progress["status"] = "error"
        progress["error"] = msg
        await _record_sync_failure(pool, account, plat, msg)


async def run_sync(account_id: int | None = None, user_id: int | None = None, client_factory=None) -> None:
    """
    Syncs every enabled account by default (the scheduled background job).
    Pass user_id to scope a run to one logged-in user's own accounts (the
    manual "Sync" button), or account_id for a single account.
    """
    if _sync_lock.locked():
        log.info("Sync already running, skipping")
        return
    async with _sync_lock:
        from datetime import datetime, timezone
        _sync_progress["running"] = True
        _sync_progress["started_at"] = datetime.now(timezone.utc).isoformat()
        _sync_progress["accounts"] = {}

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
                    await _sync_one_account(pool, account, client_factory)
                except Exception as exc:
                    # _sync_one_account records its own failures; arriving here
                    # means even that recording failed (a dead database, say).
                    # Swallow it and keep going: one broken account must never
                    # skip the accounts after it, which is exactly how a single
                    # poisoned transaction used to lose a whole scheduled run.
                    log.error(
                        "Sync of %s / %s aborted, continuing with the next account: %s",
                        account.get("platform"),
                        account.get("external_id"),
                        _error_message(exc, account),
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
            _sync_progress["running"] = False

        # The one place enrichment is kicked at boot (main.py spawns run_sync
        # and nothing else); per-job locks inside skip anything already running.
        jobs.kick_enrichment(client_factory)
