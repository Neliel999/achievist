import asyncio
import logging

import httpx

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse

from app import backup, config, db, imgproxy, jobs
from app.db import _fetch, _fetchrow
from app.deps import require_admin, require_user
from app.jobs import _enrich_hltb, _enrich_igdb, _enrich_igdb_aliases, _enrich_sgdb
from app.platforms import PLATFORMS
from app.routers import (
    admin as admin_routes,
    auth as auth_routes,
    games as games_routes,
    leaderboard as leaderboard_routes,
    statistics as statistics_routes,
    summary as summary_routes,
    users as users_routes,
)
from app.sync import _sync_lock, _sync_progress, _unlock_events, run_sync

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


@app.get("/api/sync/progress")
async def sync_progress(user: dict = Depends(require_user)):
    # Not scoped per-user: this reflects whatever background sync is
    # currently running (which could be another family member's, or the
    # scheduled all-accounts job), not just this user's. Acceptable for
    # now — it only exposes platform names and progress counts, not
    # account data — but a genuinely per-user progress view would need its
    # own tracking structure rather than this single global dict.
    return _sync_progress


@app.get("/api/unlocks/recent")
async def recent_unlocks(since: str = "", user: dict = Depends(require_user)):
    """
    Achievement-unlock events collected during syncs, for the frontend to
    poll and toast. Pass `since` back as the `unlocked_at` of the last event
    you've already shown; omit it to get the most recent handful.
    """
    events = [e for e in _unlock_events if e["user_id"] == user["id"]]
    if since:
        events = [e for e in events if e["unlocked_at"] > since]
    return {"events": events[-15:]}


@app.post("/api/sync", status_code=202)
async def trigger_sync(user: dict = Depends(require_user)):
    if _sync_lock.locked():
        raise HTTPException(status_code=409, detail="Sync already in progress")
    asyncio.create_task(run_sync(user_id=user["id"]))
    return {"status": "started"}


# ── Backups ───────────────────────────────────────────────────────────────────
# Everything Achievist knows — synced achievements and connected-account
# credentials alike — lives in Postgres, so a pg_dump backup covers all of it.

@app.get("/api/backups")
async def get_backups(admin: dict = Depends(require_admin)):
    return {
        "backups": backup.list_backups(),
        "keep_count": config.BACKUP_KEEP_COUNT,
        "interval_hours": config.BACKUP_INTERVAL_HOURS,
    }


@app.post("/api/backups", status_code=201)
async def create_backup_now(admin: dict = Depends(require_admin)):
    try:
        path = await backup.create_backup()
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"filename": path.name}


@app.get("/api/backups/{filename}")
async def download_backup(filename: str, admin: dict = Depends(require_admin)):
    try:
        path = backup.resolve_backup_path(filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Backup not found")
    return FileResponse(path, filename=filename, media_type="application/octet-stream")


@app.delete("/api/backups/{filename}", status_code=204)
async def remove_backup(filename: str, admin: dict = Depends(require_admin)):
    try:
        backup.delete_backup(filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    return None


# ── Personal data export ─────────────────────────────────────────────────────
# Self-service, per-user export — anyone can download their own library and
# unlocked achievements as JSON, no admin needed. Not a restorable dump
# (credentials are excluded, and re-importing into the shared game catalog is
# out of scope) — full restore is the admin-level pg_dump/pg_restore above.

@app.get("/api/export")
async def export_my_data(user: dict = Depends(require_user)):
    pool = await db.get_pool()
    async with pool.connection() as conn:
        data = await db.get_user_export(conn, user["id"])
    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "username": user["username"],
        "display_name": user["display_name"],
        **data,
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"achievist-export-{user['username']}-{stamp}.json"
    return JSONResponse(
        content=jsonable_encoder(payload),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── Connected-account management ─────────────────────────────────────────────

def _redact_account(row: dict) -> dict:
    """Serialize an account for the UI, masking secret credential values."""
    platform_cls = PLATFORMS.get(row["platform"])
    secret_fields = set()
    if platform_cls:
        secret_fields = {f["name"] for f in platform_cls.CONNECT_FIELDS if f.get("secret")}
        secret_fields |= set(getattr(platform_cls, "SECRET_CRED_KEYS", ()))
    creds = row.get("credentials") or {}
    safe_creds = {
        k: ("••••••" if k in secret_fields and v else v)
        for k, v in creds.items()
    }
    return {
        "id": row["id"],
        "platform": row["platform"],
        "external_id": row["external_id"],
        "display_name": row["display_name"],
        "enabled": row["enabled"],
        "status": row.get("status"),
        "last_error": row.get("last_error"),
        "last_synced_at": row.get("last_synced_at"),
        "credentials": safe_creds,
    }


@app.get("/api/platforms")
async def list_platforms(_user: dict = Depends(require_user)):
    """Connection schemas for every supported platform (drives the Settings UI)."""
    return [cls.connect_schema() for cls in PLATFORMS.values()]


@app.get("/api/accounts")
async def list_accounts(user: dict = Depends(require_user)):
    pool = await db.get_pool()
    async with pool.connection() as conn:
        rows = await db.list_accounts(conn, user["id"])
    return [_redact_account(r) for r in rows]


@app.post("/api/accounts", status_code=201)
async def connect_account(payload: dict, user: dict = Depends(require_user)):
    """
    Connect (or update) an account for the logged-in user.
    Body: {"platform": "steam", "external_id": "...", "credentials": {...}}
    For fixed-identity platforms (gw2, xbox, ubisoft) external_id is optional.
    """
    platform = (payload.get("platform") or "").strip()
    platform_cls = PLATFORMS.get(platform)
    if not platform_cls:
        raise HTTPException(status_code=400, detail=f"Unknown platform '{platform}'")

    raw_creds = payload.get("credentials") or {}
    # Drop blanks and masked placeholders so an unchanged secret keeps its value.
    creds = {
        k: v for k, v in raw_creds.items()
        if isinstance(v, str) and v.strip() and v.strip() != "••••••"
    }
    # external_id comes from a dedicated field, the credentials, or a fixed default
    external_id = (
        payload.get("external_id")
        or creds.pop("external_id", None)
        or platform_cls.EXTERNAL_ID
        or creds.get("username")  # RA: default target user to the account username
    )
    if not external_id:
        raise HTTPException(status_code=400, detail="external_id is required for this platform")

    pool = await db.get_pool()
    async with pool.connection() as conn:
        # Merge with any existing credentials so editing one field doesn't wipe the rest.
        existing = await db.get_account_by_key(conn, user["id"], platform, str(external_id))
        merged = {**(existing["credentials"] if existing else {}), **creds}

        # Validate required fields against the merged result (skip external_id).
        for field in platform_cls.CONNECT_FIELDS:
            if field["name"] == "external_id":
                continue
            if field.get("required") and not merged.get(field["name"]):
                raise HTTPException(status_code=400, detail=f"Missing required field: {field['label']}")

        await db.delete_other_accounts_for_platform(conn, user["id"], platform, str(external_id))
        account_id = await db.upsert_account(conn, user["id"], platform, str(external_id), merged)
    return {"id": account_id, "status": "connected"}


@app.delete("/api/accounts/{account_id}", status_code=204)
async def disconnect_account(account_id: int, user: dict = Depends(require_user)):
    pool = await db.get_pool()
    async with pool.connection() as conn:
        acct = await db.get_account(conn, account_id, user["id"])
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        await db.delete_account(conn, account_id, user["id"])
    return None


@app.post("/api/accounts/{account_id}/sync", status_code=202)
async def sync_account(account_id: int, user: dict = Depends(require_user)):
    if _sync_lock.locked():
        raise HTTPException(status_code=409, detail="Sync already in progress")
    pool = await db.get_pool()
    async with pool.connection() as conn:
        acct = await db.get_account(conn, account_id, user["id"])
    if not acct:
        raise HTTPException(status_code=404, detail="Account not found")
    asyncio.create_task(run_sync(account_id=account_id))
    return {"status": "started"}


@app.post("/api/xbox-dedup")
async def xbox_dedup(user: dict = Depends(require_user)):
    """
    Consolidate this user's duplicate Xbox accounts: keep the linked account
    with the most stored games and delete the others (removes duplicate
    library entries).
    """
    pool = await db.get_pool()
    async with pool.connection() as conn:
        rows = await _fetch(
            conn,
            """
            SELECT la.id, la.external_id, COUNT(ug.id) AS games
            FROM linked_accounts la
            LEFT JOIN user_games ug ON ug.linked_account_id = la.id
            WHERE la.platform = 'xbox' AND la.user_id = %s
            GROUP BY la.id, la.external_id
            ORDER BY games DESC
            """,
            user["id"],
        )
        if len(rows) <= 1:
            return {"status": "ok", "removed": 0, "kept": rows[0]["external_id"] if rows else None}
        keep = rows[0]
        removed = []
        for r in rows[1:]:
            await db.delete_account(conn, r["id"], user["id"])
            removed.append(r["external_id"])
    return {"status": "ok", "kept": keep["external_id"], "kept_games": keep["games"], "removed": removed}


@app.post("/api/xbox-dedup-games")
async def xbox_dedup_games(admin: dict = Depends(require_admin)):
    """
    Merge duplicate Xbox games: Xbox's titleHistory returns a separate titleId
    per platform release of the same game (e.g. console vs PC/Game Pass), which
    show up as visual duplicates. For each set of platform_games sharing the
    same (lowercased) name, keep the one with the most achievements earned and
    delete the rest.
    """
    pool = await db.get_pool()
    merged = []
    async with pool.connection() as conn:
        groups = await _fetch(
            conn,
            """
            SELECT lower(pg.name) AS key, array_agg(pg.id) AS ids, array_agg(pg.name) AS names
            FROM platform_games pg
            WHERE pg.platform = 'xbox'
            GROUP BY lower(pg.name)
            HAVING COUNT(*) > 1
            """,
        )
        for g in groups:
            ids = g["ids"]
            rows = await _fetch(
                conn,
                """
                SELECT pg.id, COALESCE(MAX(ug.earned_achievements), 0) AS earned,
                       COALESCE(MAX(ug.total_achievements), 0) AS total
                FROM platform_games pg
                LEFT JOIN user_games ug ON ug.platform_game_id = pg.id
                WHERE pg.id = ANY(%s)
                GROUP BY pg.id
                ORDER BY earned DESC, total DESC
                """,
                ids,
            )
            keep_id = rows[0]["id"]
            remove_ids = [r["id"] for r in rows[1:]]
            if remove_ids:
                await conn.execute("DELETE FROM platform_games WHERE id = ANY(%s)", (remove_ids,))
            merged.append({"name": g["names"][0], "kept": keep_id, "removed": remove_ids})
    return {"status": "ok", "merged": merged}


@app.get("/api/psn-service-status")
async def psn_service_status(_user: dict = Depends(require_user)):
    """Whether the backend PlayStation session is present and still valid."""
    from app.psn_auth import service_ticket_valid
    return {"signed_in": await service_ticket_valid()}


@app.post("/api/psn-service-ticket")
async def psn_service_ticket(payload: dict, _user: dict = Depends(require_user)):
    """
    Store the backend PlayStation credential from an npsso token.
    Body: {"npsso": "<64-char token from ca.account.sony.com/api/v1/ssocookie>"}
    """
    from app.psn_auth import exchange_npsso
    npsso = (payload.get("npsso") or "").strip()
    if not npsso:
        raise HTTPException(status_code=400, detail="npsso is required")
    try:
        await exchange_npsso(npsso)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "ok", "message": "PlayStation session saved. You can now add accounts by Online ID."}


@app.get("/api/xbox-service-status")
async def xbox_service_status(_user: dict = Depends(require_user)):
    """Whether a backend Xbox sign-in exists (so gamertag lookups can work)."""
    from app.xbox_auth import load_refresh_token
    return {"signed_in": bool(config.XBOX_REFRESH_TOKEN or load_refresh_token())}


@app.get("/api/xbox-setup")
async def xbox_setup(_user: dict = Depends(require_user)):
    """Start device code flow. Returns a user_code to enter at microsoft.com/devicelogin."""
    from app.xbox_auth import start_device_flow
    try:
        data = await start_device_flow()
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "user_code": data.get("user_code"),
        "verification_uri": data.get("verification_uri"),
        "device_code": data.get("device_code"),
        "expires_in_seconds": data.get("expires_in"),
        "interval": data.get("interval", 5),
        "instructions": (
            f"Go to {data.get('verification_uri')} and enter code {data.get('user_code')}. "
            f"Then poll GET /api/xbox-setup-poll?device_code=<device_code> every {data.get('interval', 5)}s until status=done."
        ),
    }


@app.get("/api/xbox-setup-poll")
async def xbox_setup_poll(device_code: str, _user: dict = Depends(require_user)):
    """Poll for device code flow completion. Call repeatedly until status=done."""
    from app.xbox_auth import poll_device_flow, get_tokens
    try:
        refresh_token = await poll_device_flow(device_code)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if refresh_token is None:
        return {"status": "pending"}
    try:
        tokens = await get_tokens(refresh_token)
        xuid = tokens.xuid
    except Exception as e:
        xuid = "unknown"
        log.warning("Could not fetch XUID after auth: %s", e)
    return {
        "status": "done",
        "xuid": xuid,
        "message": "Xbox authenticated successfully. The refresh token has been saved. Run a sync to import your games.",
        "env_hint": f"You can also set XBOX_REFRESH_TOKEN={refresh_token} in your .env for persistence across container recreations.",
    }


@app.get("/api/gog-setup")
async def gog_setup(_user: dict = Depends(require_user)):
    """
    Start GOG sign-in: returns the GOG authorize URL to open in a browser.

    GOG's public Galaxy client has a fixed redirect_uri
    (embed.gog.com/on_login_success?origin=client) and no device-code flow, so
    after logging in the user lands on a GOG page whose URL contains ?code=...
    — they paste that code/URL back via POST /api/gog-setup.
    """
    from app import gog_auth
    return {"authorize_url": gog_auth.authorize_url()}


@app.post("/api/gog-setup")
async def gog_setup_submit(payload: dict, user: dict = Depends(require_user)):
    """
    Exchange a pasted GOG authorization code for tokens and connect the account.
    Body: {"code": "<code or full on_login_success URL>"}
    The account is keyed by the numeric GOG user id; tokens are stored in its
    credentials JSON (masked in API responses via SECRET_CRED_KEYS).
    """
    from app import gog_auth
    try:
        code = gog_auth.extract_code(payload.get("code") or "")
        tokens = await gog_auth.exchange_code(code)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    user_id = str(tokens.get("user_id") or "")
    if not user_id:
        raise HTTPException(status_code=400, detail="GOG token response had no user_id")
    creds = gog_auth.creds_from_token_response(tokens)
    user_data = await gog_auth.fetch_user_data(creds["access_token"])
    username = user_data.get("username") or None
    pool = await db.get_pool()
    async with pool.connection() as conn:
        await db.delete_other_accounts_for_platform(conn, user["id"], "gog", user_id)
        account_id = await db.upsert_account(conn, user["id"], "gog", user_id, creds, display_name=username)
        await conn.commit()
    return {"status": "connected", "id": account_id, "external_id": user_id, "username": username}


@app.get("/api/xbox-360-debug")
async def xbox_360_debug(game_id: int, xuid: str | None = None, *, admin: dict = Depends(require_admin)):
    """
    Return raw contract v1/v2 achievement API responses for a 360 game (use
    the Achievist game_id from /game/<id> URL).

    Always querying tokens.xuid (the backend's signed-in account) used to be
    a real trap here: "one backend Xbox sign-in authorizes all lookups, then
    individual accounts get added by gamertag" means the game's actual owner
    can easily be a *different* xuid than the signed-in one. Querying the
    wrong xuid returns a perfectly well-formed 200 with an empty achievement
    list — indistinguishable from "this account genuinely has nothing here"
    unless you know to doubt it. linked_accounts.external_id *is* the xuid
    for xbox (every account is keyed by xuid, gamertag or not — see
    XboxPlatform.sync), so the right one can be looked up instead of assumed.
    Pass ?xuid= explicitly to check a specific account anyway (e.g. one that
    doesn't currently have a user_games row for this title).
    """
    from app.xbox_auth import get_tokens, load_refresh_token
    from app.platforms.xbox import _xbl_headers, _ACH, _TITLEHUB
    pool = await db.get_pool()
    async with pool.connection() as conn:
        row = await _fetchrow(conn, "SELECT platform_app_id, name FROM platform_games WHERE id = %s", game_id)
        if not row:
            raise HTTPException(status_code=404, detail=f"Game {game_id} not found")
        title_id = row["platform_app_id"]
        game_name = (row["name"] or "").strip().lower()

        owners = await _fetch(
            conn,
            "SELECT DISTINCT la.external_id AS xuid, la.display_name, u.username "
            "FROM user_games ug "
            "JOIN linked_accounts la ON la.id = ug.linked_account_id "
            "JOIN users u ON u.id = la.user_id "
            "WHERE ug.platform_game_id = %s AND la.platform = 'xbox'",
            game_id,
        )

    refresh_token = config.XBOX_REFRESH_TOKEN or load_refresh_token()
    if not refresh_token:
        raise HTTPException(status_code=400, detail="Xbox not configured")
    tokens = await get_tokens(refresh_token)

    # Explicit ?xuid= wins; otherwise check every account that actually owns
    # this game (usually one, but nothing stops two family members owning
    # the same title under different Xbox accounts).
    targets = (
        [{"xuid": xuid, "display_name": None, "username": None}] if xuid
        else (owners or [{"xuid": tokens.xuid, "display_name": None, "username": "(signed-in account; no owner found)"}])
    )

    async with httpx.AsyncClient(timeout=30) as client:
        title_v1_resp = await client.get(
            f"{_ACH}/titles/{title_id}/achievements",
            params={"maxItems": 5},
            headers=_xbl_headers(tokens, contract="1"),
        )
        title_v2_resp = await client.get(
            f"{_ACH}/titles/{title_id}/achievements",
            params={"maxItems": 5},
            headers=_xbl_headers(tokens, contract="2"),
        )

        per_account = []
        for owner in targets:
            user_v1_resp = await client.get(
                f"{_ACH}/users/xuid({owner['xuid']})/achievements",
                params={"titleId": title_id, "maxItems": 5},
                headers=_xbl_headers(tokens, contract="1"),
            )
            user_v2_resp = await client.get(
                f"{_ACH}/users/xuid({owner['xuid']})/achievements",
                params={"titleId": title_id, "maxItems": 5},
                headers=_xbl_headers(tokens, contract="2"),
            )

            # The sync path deliberately keeps only one Xbox titleId per game
            # *name* (titleHistory can list a console release and a separate
            # re-listing — e.g. a backward-compatibility relist — as two
            # different titleIds for what is visibly the same game), to
            # avoid showing duplicate rows. That collapsing only decides
            # which titleId's achievements get *fetched* — it never merges
            # the two — so if real unlocks are split across both titleIds,
            # whichever one loses the "best" comparison is invisible to the
            # app forever, not just this sync. Surfacing every titleId under
            # this name here is how to tell whether that's actually happening
            # rather than guessing at a second sync-logic fix blind.
            other_titles = []
            titlehub_resp = await client.get(
                f"{_TITLEHUB}/users/xuid({owner['xuid']})/titles/titleHistory/decoration/Achievement",
                headers=_xbl_headers(tokens),
            )
            if titlehub_resp.status_code == 200:
                for t in titlehub_resp.json().get("titles") or []:
                    if (t.get("name") or "").strip().lower() != game_name:
                        continue
                    if str(t.get("titleId")) == title_id:
                        continue
                    ach = t.get("achievement") or {}
                    other_titles.append({
                        "titleId": t.get("titleId"),
                        "currentAchievements": ach.get("currentAchievements"),
                        "totalAchievements": ach.get("totalAchievements"),
                    })

            per_account.append({
                "xuid": owner["xuid"],
                "account": owner["display_name"] or owner["username"],
                "user_v1_status": user_v1_resp.status_code,
                "user_v1_sample": user_v1_resp.json() if user_v1_resp.status_code == 200 else user_v1_resp.text,
                "user_v2_status": user_v2_resp.status_code,
                "user_v2_sample": user_v2_resp.json() if user_v2_resp.status_code == 200 else user_v2_resp.text,
                # Non-empty here means real achievements are likely split
                # across two titleIds for this game and the sync's per-name
                # "keep the best one" dedup is hiding the other set.
                "other_titleids_same_name": other_titles,
            })

    return {
        "game_id": game_id,
        "xbox_title_id": title_id,
        "signed_in_xuid": tokens.xuid,
        "title_v1_status": title_v1_resp.status_code,
        "title_v1_sample": title_v1_resp.json() if title_v1_resp.status_code == 200 else title_v1_resp.text,
        "title_v2_status": title_v2_resp.status_code,
        "title_v2_sample": title_v2_resp.json() if title_v2_resp.status_code == 200 else title_v2_resp.text,
        "accounts_checked": per_account,
    }


async def status():
    pool = await db.get_pool()
    async with pool.connection() as conn:
        accounts = await _fetch(
            conn,
            "SELECT id, platform, external_id, display_name, enabled, last_synced_at FROM linked_accounts",
        )
        runs = await _fetch(
            conn,
            "SELECT id, platform, started_at, finished_at, status, detail FROM sync_runs ORDER BY started_at DESC LIMIT 10",
        )
    return {
        "syncing": _sync_lock.locked(),
        "accounts": [dict(r) for r in accounts],
        "recent_runs": [dict(r) for r in runs],
    }


@app.get("/api/exophase-debug")
async def exophase_debug(admin: dict = Depends(require_admin)):
    """Debug Exophase integration: show games list fetch result and sample icon lookup."""
    from app.platforms.exophase import (
        _EXOPHASE_TITLE_ALIASES,
        _to_slug,
        fetch_earned_icons,
        fetch_games_list,
    )

    if not config.EXOPHASE_PLAYER_ID:
        return {"error": "EXOPHASE_PLAYER_ID not configured"}

    access_token = config.EXOPHASE_ACCESS_TOKEN
    if not access_token:
        return {"error": "EXOPHASE_ACCESS_TOKEN not set — copy the ACCESS_TOKEN cookie from your browser on exophase.com"}

    pool = await db.get_pool()
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            exo_games = await fetch_games_list(client, config.EXOPHASE_PLAYER_ID, access_token)
        except Exception as e:
            return {"error": f"Games list fetch failed: {e}"}

    xbox_360_games = [g for g in exo_games if g["is_360"]]
    all_games_slugs = {_to_slug(g["title"]): g["master_id"] for g in exo_games}
    xbox_360_slugs = {_to_slug(g["title"]): g["master_id"] for g in xbox_360_games}

    # Get Xbox games in our DB that have achievements with no icons
    async with pool.connection() as conn:
        db_rows = await _fetch(
            conn,
            """
            SELECT DISTINCT pg.name, COUNT(a.id) FILTER (WHERE a.icon_url IS NULL) AS missing_icons
            FROM platform_games pg
            JOIN achievements a ON a.platform_game_id = pg.id
            WHERE pg.platform = 'xbox'
            GROUP BY pg.name
            ORDER BY missing_icons DESC
            """,
        )

    match_results = []
    for row in db_rows:
        db_slug = _to_slug(row["name"])
        exo_slug = _EXOPHASE_TITLE_ALIASES.get(db_slug, db_slug)
        aliased = exo_slug != db_slug
        match_results.append({
            "db_game": row["name"],
            "slug": db_slug,
            "exo_slug": exo_slug if aliased else None,
            "missing_icons": row["missing_icons"],
            "exophase_match": all_games_slugs.get(exo_slug),
            "is_360_match": xbox_360_slugs.get(exo_slug),
        })

    return {
        "exophase_total_games": len(exo_games),
        "exophase_360_games": len(xbox_360_games),
        "exophase_360_titles": [g["title"] for g in xbox_360_games],
        "db_xbox_games_with_missing_icons": match_results,
    }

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
