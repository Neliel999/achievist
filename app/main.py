"""Application composition root.

Nothing here but wiring: the lifespan (schema, migrations, background passes,
scheduler), the FastAPI app, the router mounts and the SPA fallback at the
bottom. Every route lives in app/routers/, so this module stays small and
conflict-free; tests/test_route_inventory.py freezes the surface it mounts.
"""

import logging
import os

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

from app import auth, config, db, jobs, logbuf, redact
from app.db.repositories.accounts import account_exists, upsert_account
from app.db.repositories.repair import cleanup_legacy_xbox_achievement_data
from app.db.repositories.users import get_first_admin_id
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
from app.sync import SyncService

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
# Keep the tail of the log in memory alongside the normal stderr handler, for
# GET /api/diagnostics/logs (see app/logbuf.py — bounded, and redacted on read).
logbuf.install()
log = logging.getLogger(__name__)

# The admin-password file helpers live in app/auth.py next to the other
# credential-file primitives; the composition root only wires them together.
redact.register_secret_loader(auth.admin_password_file_loader)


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
        deliver_password=None if admin_password else auth.write_admin_password_file,
    )
    if migrated_password:
        auth.announce_admin_migration(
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

    # The sync service is created at the composition root and lives on
    # app.state; routes receive it via Depends(get_sync_service). jobs.register()
    # subscribes the enrichment kick to its on_finished hooks, which is how
    # sync reaches jobs without importing them.
    sync_service = app.state.sync_service
    jobs.register(sync_service)

    # Boot sync only — its post-run hooks kick the enrichment jobs
    # (jobs.kick_enrichment() via on_finished), so kicking them here
    # too would run every enrichment job twice at boot.
    jobs.spawn(sync_service.run(), name="sync:boot")

    await jobs.register_jobs(sync_service)

    yield

    jobs.shutdown()
    if db._pool:
        await db._pool.close()


app = FastAPI(title="Achievist", lifespan=lifespan)

# The one SyncService instance for this process, stored on app.state so the
# routes can depend on it (app/deps.py get_sync_service) and the lifespan can
# wire the jobs to it. Created here rather than in the lifespan so test
# clients that never run the lifespan still resolve the dependency.
app.state.sync_service = SyncService()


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
    # API paths are never SPA routes: a mistyped or removed /api/... endpoint
    # must surface as a real 404 JSON, not index.html with a 200.
    if full_path == "api" or full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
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
