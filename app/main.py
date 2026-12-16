"""Application composition root.

Nothing here but wiring: the lifespan (schema, migrations, background passes,
scheduler), the FastAPI app, the router mounts and the SPA fallback at the
bottom. Every route lives in app/routers/, so this module stays small and
conflict-free; tests/test_route_inventory.py freezes the surface it mounts.
"""

import asyncio
import logging
import os

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app import config, db, jobs, logbuf, redact
from app.db.accounts import account_exists, upsert_account
from app.db.repair import cleanup_legacy_xbox_achievement_data
from app.db.users import get_first_admin_id
from app.jobs import (
    _enrich_hltb,
    _enrich_igdb,
    _enrich_igdb_aliases,
    _enrich_sgdb,
)
from app.routers import (
    accounts as accounts_routes,
    admin as admin_routes,
    auth as auth_routes,
    debug as debug_routes,
    diagnostics as diagnostics_routes,
    games as games_routes,
    img as img_routes,
    leaderboard as leaderboard_routes,
    ops as ops_routes,
    setup as setup_routes,
    statistics as statistics_routes,
    summary as summary_routes,
    users as users_routes,
)
from app.sync import run_sync

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
# Keep the tail of the log in memory alongside the normal stderr handler, for
# GET /api/diagnostics/logs (see app/logbuf.py — bounded, and redacted on read).
logbuf.install()
log = logging.getLogger(__name__)

# The generated admin password is handed over the same way the platform tokens
# are: as a 0600 file in the container's state dir (_TOKEN_FILE in
# app/xbox_auth.py and app/psn_auth.py, and IMG_PROXY_CACHE_DIR). Never in a
# log line — journald/docker logs are readable by anyone with host access and
# get pasted into bug reports verbatim.
_ADMIN_PASSWORD_FILE = Path("/data/admin_initial_password.txt")


def _admin_password_file_loader() -> list[str]:
    """The generated admin password, if its 0600 file still exists, as a scrub
    target: the value must never reach a log line that leaves the process."""
    try:
        return [_ADMIN_PASSWORD_FILE.read_text().strip()]
    except OSError:
        return []


redact.register_secret_loader(_admin_password_file_loader)


def _write_admin_password_file(password: str) -> bool:
    """Write the generated admin password 0600. False if that failed.

    0600 before the first byte: O_CREAT's mode only applies to a file this
    call creates, and an existing wider-mode file must not hold the plaintext
    even momentarily, so the descriptor is fchmod'ed before the write.
    O_NOFOLLOW refuses a symlink planted at the path (the open fails with
    ELOOP) rather than following it to somewhere we cannot chmod.
    """
    try:
        _ADMIN_PASSWORD_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(
            _ADMIN_PASSWORD_FILE,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
            0o600,
        )
        try:
            os.fchmod(fd, 0o600)  # the mode that matters, before any write
            handle = os.fdopen(fd, "w", encoding="utf-8")
        except OSError:
            os.close(fd)
            raise
        with handle:
            handle.write(password + "\n")
        # Belt and braces: fchmod above is what guarantees the pre-write mode,
        # this re-asserts it on the path (and would catch a replacement).
        os.chmod(_ADMIN_PASSWORD_FILE, 0o600)
        return True
    except OSError as e:
        log.error(
            "Could not write the generated admin password to %s: %s",
            _ADMIN_PASSWORD_FILE, e,
        )
        return False


def _announce_admin_migration(*, password_from_env: bool, generated: str | None = None) -> None:
    """Tell the operator an admin account was created — never with the password."""
    log.warning("=" * 60)
    log.warning("Migrated existing data to a new admin account (username: admin).")
    if password_from_env:
        log.warning("Password: the value of ADMIN_PASSWORD from the environment.")
    elif generated and (_ADMIN_PASSWORD_FILE.exists() or _write_admin_password_file(generated)):
        # The migration already delivered it via the deliver_password callback;
        # the write here is only a fallback for callers that passed none.
        log.warning(
            "Password written to %s (permissions 0600) — delete it after "
            "changing the password.", _ADMIN_PASSWORD_FILE,
        )
    else:
        log.warning(
            "No password was logged, and it could not be written to %s. Set "
            "ADMIN_PASSWORD and restart, or reset the admin password in the database.",
            _ADMIN_PASSWORD_FILE,
        )
    log.warning("Log in and change this password from Account Settings.")
    log.warning("=" * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Re-attach after uvicorn's own logging config: dictConfig replaces the
    # handlers of the loggers it configures, so a handler added at import time
    # on "uvicorn" would be wiped before the first request.
    logbuf.install()

    pool = await db.get_pool()
    await db.apply_schema(pool)

    # One-time migration: deployments that predate multi-user support get
    # their existing data attached to a freshly created admin account. The
    # password is never logged: it either came from ADMIN_PASSWORD (so the
    # operator already has it) or is delivered to a 0600 file BEFORE the
    # admin row is created — a failed write leaves the migration undone so
    # the next start retries instead of locking the account out.
    admin_password = config.ADMIN_PASSWORD or None
    migrated_password = await db.migrate_single_user_to_admin(
        pool,
        password=admin_password,
        deliver_password=None if admin_password else _write_admin_password_file,
    )
    if migrated_password:
        _announce_admin_migration(
            password_from_env=bool(admin_password),
            generated=None if admin_password else migrated_password,
        )

    # One-time migration: seed DB-backed accounts from any legacy .env config.
    # Only fills in platforms that don't already have a connected account, so
    # credentials edited in the UI are never overwritten by stale env values.
    # Env vars are server-level config (the operator's own credentials), so
    # these attach to the first admin account — skipped entirely if no admin
    # exists yet (a brand new install where first-run setup hasn't happened).
    env_seeds = config.env_seed_accounts()
    if env_seeds:
        async with pool.connection() as conn:
            admin_id = await get_first_admin_id(conn)
        if admin_id:
            for seed in env_seeds:
                async with pool.connection() as conn:
                    if not await account_exists(conn, admin_id, seed["platform"]):
                        await upsert_account(
                            conn, admin_id, seed["platform"], seed["external_id"],
                            seed["credentials"], seed.get("display_name"),
                        )
                        log.info("Seeded %s account from environment", seed["platform"])

    # One-time (but idempotent) repair for legacy Xbox 360 achievement data
    # corruption — see cleanup_legacy_xbox_achievement_data for details.
    async with pool.connection() as conn:
        cleanup_counts = await cleanup_legacy_xbox_achievement_data(conn)
        await conn.commit()
    if any(cleanup_counts.values()):
        log.info("Xbox 360 achievement data cleanup: %s", cleanup_counts)

    asyncio.create_task(run_sync())
    asyncio.create_task(_enrich_hltb())
    asyncio.create_task(_enrich_igdb())
    asyncio.create_task(_enrich_igdb_aliases())
    asyncio.create_task(_enrich_sgdb())

    await jobs.register_jobs()

    yield

    jobs.shutdown()
    if db._pool:
        await db._pool.close()


app = FastAPI(title="Achievist", lifespan=lifespan)


# Route groups split out of this module (app/routers/). tests/test_route_inventory.py
# freezes the surface; only the static-before-parameterized ordering within a
# prefix family is load-bearing, and each router keeps that inside itself.
app.include_router(auth_routes.router)
app.include_router(users_routes.router)
app.include_router(leaderboard_routes.router)
app.include_router(summary_routes.router)
app.include_router(games_routes.router)
app.include_router(statistics_routes.router)
app.include_router(admin_routes.router)
app.include_router(ops_routes.router)
app.include_router(accounts_routes.router)
app.include_router(setup_routes.router)
app.include_router(debug_routes.router)
app.include_router(diagnostics_routes.router)
app.include_router(img_routes.router)


import mimetypes

# Serve the built React SPA from app/webdist (produced by `vite build`).
# Falls back to the legacy static dir if the build output isn't present.
_WEB_DIR = os.path.abspath("app/webdist" if os.path.isdir("app/webdist") else "app/static")

# Not in Python's default table, and FileResponse guesses the content type
# from the extension. Without this the manifest goes out as octet-stream and
# the browser declines to treat the app as installable.
mimetypes.add_type("application/manifest+json", ".webmanifest")
_INDEX = os.path.join(_WEB_DIR, "index.html")


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    # Serve real build assets (JS/CSS/images) directly; fall back to index.html
    # for client-side routes so the SPA can handle them.
    if full_path:
        candidate = os.path.normpath(os.path.join(_WEB_DIR, full_path))
        # Confine to the web dir itself: a bare prefix match also accepts a
        # sibling directory sharing the name (webdist-evil next to webdist),
        # so compare against the directory *plus* a separator (or the index).
        if (candidate == _INDEX or candidate.startswith(_WEB_DIR + os.sep)) and os.path.isfile(candidate):
            return FileResponse(candidate)
    return FileResponse(_INDEX)
