import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse

from app import config, db, imgproxy, jobs
from app.db import _fetchrow
from app.jobs import _enrich_hltb, _enrich_igdb, _enrich_igdb_aliases, _enrich_sgdb
from app.routers import (
    accounts as accounts_routes,
    admin as admin_routes,
    auth as auth_routes,
    debug as debug_routes,
    games as games_routes,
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
            admin = await _fetchrow(conn, "SELECT id FROM users WHERE is_admin ORDER BY id LIMIT 1")
        if admin:
            for seed in env_seeds:
                async with pool.connection() as conn:
                    if not await db.account_exists(conn, admin["id"], seed["platform"]):
                        await db.upsert_account(
                            conn, admin["id"], seed["platform"], seed["external_id"],
                            seed["credentials"], seed.get("display_name"),
                        )
                        log.info("Seeded %s account from environment", seed["platform"])

    # One-time (but idempotent) repair for legacy Xbox 360 achievement data
    # corruption — see db.cleanup_legacy_xbox_achievement_data for details.
    async with pool.connection() as conn:
        cleanup_counts = await db.cleanup_legacy_xbox_achievement_data(conn)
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

    jobs._scheduler.shutdown(wait=False)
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


@app.get("/api/img")
async def proxy_image(request: Request, url: str = Query(..., max_length=2048)):
    """Proxy a remote image through the backend (allowlist + disk cache in
    app/imgproxy.py), so clients that cannot reach the CDN directly still
    see covers/icons. Non-allowlisted hosts are rejected with 400, and the
    per-IP budget in imgproxy.allow_request keeps the public endpoint from
    being used to hammer upstream hosts."""
    retry_after = imgproxy.allow_request(request.client.host if request.client else "unknown")
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="rate limited",
            headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
        )
    if not imgproxy.host_allowed(url):
        # Errors must never be cached by the browser or an intermediary: only
        # successful proxied bodies carry the immutable cache header.
        raise HTTPException(status_code=400, detail="host not allowed", headers={"Cache-Control": "no-store"})
    try:
        result = await imgproxy.fetch_image(url)
    except imgproxy.Throttled:
        # Admission control, not an upstream failure — say so, and tell the
        # client when to retry.
        raise HTTPException(
            status_code=503,
            detail="too many in-flight image fetches",
            headers={"Retry-After": "5", "Cache-Control": "no-store"},
        )
    if result is None:
        # Nothing was cached on this path (e.g. upstream over the size cap),
        # so stale-if-error has nothing to serve — fail loudly but uncached.
        raise HTTPException(status_code=502, detail="upstream fetch failed", headers={"Cache-Control": "no-store"})
    body, content_type = result
    return Response(
        content=body,
        headers={
            "Content-Type": content_type,
            "Cache-Control": "public, max-age=31536000, immutable",
            # imgproxy downgrades non-image content types (incl. SVG) to
            # application/octet-stream. nosniff stops MIME sniffing, but the
            # header that actually prevents markup from rendering/executing
            # on direct navigation is the sandboxed CSP — keep both.
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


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
        if candidate.startswith(_WEB_DIR) and os.path.isfile(candidate):
            return FileResponse(candidate)
    return FileResponse(_INDEX)
