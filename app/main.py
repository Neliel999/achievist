"""Application composition root.

Nothing here but wiring: the lifespan (schema, migrations, background passes,
scheduler), the FastAPI app, the router mounts and the SPA fallback at the
bottom. Every route lives in app/routers/, so this module stays small and
conflict-free; tests/test_route_inventory.py freezes the surface it mounts.
"""

import asyncio
import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app import config, db, jobs
from app.db.accounts import account_exists, upsert_account
from app.db.repair import cleanup_legacy_xbox_achievement_data, encrypt_plaintext_credentials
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
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await db.get_pool()
    await db.apply_schema(pool)

    # One-time migration: deployments that predate multi-user support get
    # their existing data attached to a freshly created admin account.
    generated_password = await db.migrate_single_user_to_admin(pool)
    if generated_password:
        log.warning("=" * 60)
        log.warning("Migrated existing data to a new admin account.")
        log.warning("  username: admin")
        log.warning("  password: %s", generated_password)
        log.warning("Log in and change this password from Account Settings.")
        log.warning("=" * 60)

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

    # One-time (but idempotent) migration: seal any credentials still stored as
    # plaintext now that a CREDENTIALS_* key is configured. Accounts connected
    # from here on are written sealed by upsert_account; this catches the rows
    # that predate the key. A no-op when no key is set — see app/crypto.py for
    # the degraded, unencrypted mode.
    async with pool.connection() as conn:
        sealed = await encrypt_plaintext_credentials(conn)
        await conn.commit()
    if sealed:
        log.info("Encrypted stored credentials for %d linked account(s)", sealed)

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
app.include_router(img_routes.router)


import mimetypes
import os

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
