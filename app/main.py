import asyncio
import logging

import httpx
from contextlib import asynccontextmanager

from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import backup, config, db, hltb as hltb_names, imgproxy, jobs
from app.db import _fetch, _fetchrow
from app.deps import require_admin, require_user
from app.jobs import (
    _enrich_exophase_360_icons,
    _enrich_hltb,
    _enrich_igdb,
    _enrich_igdb_aliases,
    _enrich_sgdb,
)
from app.platforms import PLATFORMS
from app.routers import (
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


@app.get("/api/hltb-test")
async def hltb_test(name: str = Query(...), admin: dict = Depends(require_admin)):
    """Test HLTB search for a game name. Use to verify the library works."""
    try:
        from howlongtobeatpy import HowLongToBeat
    except ImportError:
        return {"error": "howlongtobeatpy not installed"}
    query = hltb_names.clean_name(name)
    try:
        results = await HowLongToBeat(0.0).async_search(query)
        if not results:
            return {"error": "no results", "name": name, "searched": query}
        best = max(results, key=lambda r: r.similarity)
        return {
            "name": name,
            "searched": query,
            "matched": best.game_name,
            "similarity": best.similarity,
            "main_story": best.main_story,
            "main_extra": best.main_extra,
            "completionist": best.completionist,
        }
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/exophase-origin-debug")
async def exophase_origin_debug(
    game_id: int | None = Query(None),
    player_id: int | None = Query(None),
    environment: str = Query("origin"),
    admin: dict = Depends(require_admin),
):
    """
    Temporary diagnostic: dumps Exophase's raw public API response for a
    given environment (e.g. "origin" for EA, "uplay" for Ubisoft), using the
    already-configured Exophase session (EXOPHASE_PLAYER_ID/EXOPHASE_ACCESS_TOKEN
    — the same ones the Xbox 360 icon-enrichment feature uses).

    With no game_id/player_id: dumps the raw games list for `environment`.
    With ?game_id=&player_id=: dumps the raw "earned achievements" response
    for that game (player_id here is Exophase's per-game master_playerid,
    found in the games-list dump, not our own EXOPHASE_PLAYER_ID).
    """
    from app.platforms.exophase import _API, _BASE_HEADERS

    if not config.EXOPHASE_PLAYER_ID or not config.EXOPHASE_ACCESS_TOKEN:
        return {"error": "EXOPHASE_PLAYER_ID / EXOPHASE_ACCESS_TOKEN not configured."}

    headers = dict(_BASE_HEADERS)
    headers["Cookie"] = f"ACCESS_TOKEN={config.EXOPHASE_ACCESS_TOKEN}"

    async with httpx.AsyncClient(timeout=30) as client:
        if game_id and player_id:
            r = await client.get(
                f"{_API}/public/player/{player_id}/game/{game_id}/earned",
                params={"last": 9999999999999},
                headers=headers,
            )
        else:
            r = await client.get(
                f"{_API}/public/player/{config.EXOPHASE_PLAYER_ID}/games",
                params={"page": 1, "environment": environment, "sort": 1, "showHidden": 0, "query": ""},
                headers=headers,
            )
        result = {"status_code": r.status_code}
        try:
            result["body"] = r.json()
        except Exception:
            result["body_text"] = r.text[:2000]
        return result


@app.get("/api/exophase-match-debug")
async def exophase_match_debug(
    exo_slug: str = Query(...),
    page_type: str = Query("achievements"),
    master_playerid: int = Query(...),
    master_id: int = Query(...),
    admin: dict = Depends(require_admin),
):
    """
    Temporary diagnostic: some unlocked achievements aren't showing as
    unlocked after the HTML-parser rewrite, meaning the earned-feed's slug
    doesn't always line up with the achievements page's href-derived slug.
    This reports both slug sets and exactly which earned slugs have no
    matching page award, so the mismatch pattern can be seen directly
    instead of guessed at.
    """
    from app.platforms.exophase import fetch_game_page_awards, fetch_earned

    awards = await fetch_game_page_awards(exo_slug, page_type)
    earned = await fetch_earned(master_playerid, master_id)

    page_slugs = {a["slug"] for a in awards if a.get("slug")}
    earned_slugs = set(earned)

    return {
        "page_award_count": len(awards),
        "earned_count": len(earned),
        "earned_not_matched_in_page": sorted(earned_slugs - page_slugs),
        "page_slugs_sample": sorted(page_slugs)[:15],
        "earned_slugs_sample": sorted(earned_slugs)[:15],
    }


@app.get("/api/exophase-page-debug")
async def exophase_page_debug(
    exo_slug: str = Query(...),
    page_type: str = Query("achievements"),
    admin: dict = Depends(require_admin),
):
    """
    Temporary diagnostic: fetches an Exophase game achievements/challenges
    page and reports what the real scraper (fetch_game_page_awards, the
    HTML-parser-based one actually used by sync) finds, plus a raw HTML
    snippet — to check whether the page renders the achievement grid as
    static HTML at all for a given environment/game.
    """
    from app.platforms.exophase import fetch_game_page_awards, _PAGE_HEADERS

    awards = await fetch_game_page_awards(exo_slug, page_type)

    url = f"https://www.exophase.com/game/{exo_slug}/{page_type}/"
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        r = await client.get(url, headers=_PAGE_HEADERS)

    text = r.text
    # Find where the achievement grid actually starts, whatever its real
    # class names turn out to be, instead of guessing blind again.
    idx = text.lower().find("award-image")
    if idx == -1:
        idx = text.lower().find("data-tippy-content")
    if idx == -1:
        idx = text.lower().find("achievement")
    context = text[max(0, idx - 200):idx + 2000] if idx != -1 else None

    return {
        "url": url,
        "status_code": r.status_code,
        "awards_found": len(awards),
        "sample_awards": awards[:5],
        "html_length": len(text),
        "found_marker_at": idx if idx != -1 else None,
        "context_around_marker": context,
        "head_snippet": text[:1500] if idx == -1 else None,
    }


@app.post("/api/exophase-refresh", status_code=202)
async def exophase_refresh(admin: dict = Depends(require_admin)):
    """Clear all Exophase-sourced icons and re-enrich from scratch."""
    pool = await db.get_pool()
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE achievements SET icon_url = NULL "
            "WHERE icon_url LIKE '%exophase%'"
        )
    asyncio.create_task(_enrich_exophase_360_icons())
    return {"status": "started"}


@app.post("/api/exophase-import-icons")
async def exophase_import_icons(payload: dict, admin: dict = Depends(require_admin)):
    """
    Accept a JSON body {game_name: str, icons: {achievement_name: icon_url}}
    and update matching achievements in the DB.
    """
    from app.platforms.exophase import _to_slug

    game_name = payload.get("game_name", "")
    icons: dict = payload.get("icons") or {}
    if not game_name or not icons:
        return {"error": "game_name and icons required"}

    pool = await db.get_pool()
    matched = None
    async with pool.connection() as conn:
        rows = await _fetch(
            conn,
            """
            SELECT a.id, a.name FROM achievements a
            JOIN platform_games pg ON pg.id = a.platform_game_id
            WHERE pg.platform = 'xbox' AND pg.name = %s
            """,
            game_name,
        )

    if not rows:
        # Try slug match, then prefix match (e.g. DB "Guitar Hero III" vs Exophase "Guitar Hero III: Legends of Rock")
        async with pool.connection() as conn:
            all_games = await _fetch(conn, "SELECT id, name FROM platform_games WHERE platform = 'xbox'")
        db_slug = _to_slug(game_name)
        matched = next((g for g in all_games if _to_slug(g["name"]) == db_slug), None)
        if not matched:
            matched = next((g for g in all_games if db_slug.startswith(_to_slug(g["name"]) + "-") or _to_slug(g["name"]).startswith(db_slug + "-")), None)
        if not matched:
            return {"error": f"No xbox game found matching '{game_name}'"}
        async with pool.connection() as conn:
            rows = await _fetch(
                conn,
                "SELECT a.id, a.name FROM achievements a WHERE a.platform_game_id = %s",
                matched["id"],
            )

    updated = 0
    created = 0
    slug_icons = {_to_slug(k): v for k, v in icons.items()}

    # Determine platform_game_id for potential inserts
    async with pool.connection() as conn:
        pg_row = await _fetchrow(
            conn,
            "SELECT id FROM platform_games WHERE platform = 'xbox' AND name = %s",
            game_name,
        )
        if not pg_row and matched:
            pg_id = matched["id"]
        elif pg_row:
            pg_id = pg_row["id"]
        else:
            pg_id = None

        # The account(s) that actually own this game, not just any xbox
        # account. This used to be "SELECT ... LIMIT 1" — the first xbox
        # linked_account by whatever order Postgres felt like, regardless
        # of whether it had ever played this game. In a household with more
        # than one Xbox account that silently attached every newly-created
        # achievement row to the wrong person, whose stats then showed it
        # forever "locked, no data" no matter what the right account had
        # actually earned. A game can also legitimately be owned by more
        # than one family member, so this creates a row for every real owner.
        owner_ids = [
            r["linked_account_id"] for r in await _fetch(
                conn,
                "SELECT DISTINCT ug.linked_account_id FROM user_games ug "
                "JOIN linked_accounts la ON la.id = ug.linked_account_id "
                "WHERE ug.platform_game_id = %s AND la.platform = 'xbox'",
                pg_id,
            )
        ] if pg_id else []

    async with pool.connection() as conn:
        existing_slugs = {_to_slug(ach["name"]) for ach in rows}
        for ach in rows:
            icon_url = slug_icons.get(_to_slug(ach["name"]))
            if icon_url:
                await conn.execute(
                    "UPDATE achievements SET icon_url = %s WHERE id = %s",
                    (icon_url, ach["id"]),
                )
                updated += 1

        # Create achievements that don't exist in DB yet
        if pg_id and owner_ids:
            for name, icon_url in icons.items():
                slug = _to_slug(name)
                if slug not in existing_slugs:
                    synth_id = f"exo-{slug}"
                    ach_id = await db.upsert_achievement(
                        conn, pg_id, synth_id, name, None, icon_url, None, None
                    )
                    for linked_id in owner_ids:
                        await db.upsert_user_achievement(conn, linked_id, ach_id, False, None)
                    created += 1

    return {"game_name": game_name, "achievements_found": len(rows), "icons_updated": updated, "achievements_created": created}


@app.post("/api/hltb-refresh", status_code=202)
async def hltb_refresh(admin: dict = Depends(require_admin)):
    """Reset all HLTB data and re-enrich from scratch."""
    pool = await db.get_pool()
    async with pool.connection() as conn:
        await conn.execute("UPDATE platform_games SET hltb_main=NULL, hltb_extra=NULL, hltb_complete=NULL")
    asyncio.create_task(_enrich_hltb())
    return {"status": "started"}


@app.post("/api/igdb-refresh", status_code=202)
async def igdb_refresh(platform: str | None = None, *, admin: dict = Depends(require_admin)):
    """Re-run IGDB enrichment including previously failed (-1) lookups.
    Pass ?platform=xbox to reset and retry only Xbox games."""
    pool = await db.get_pool()
    if platform:
        async with pool.connection() as conn:
            await conn.execute(
                "UPDATE platform_games SET igdb_id = NULL WHERE platform = %s AND igdb_id = -1",
                (platform,),
            )
        log.info("Reset failed IGDB lookups for platform=%s", platform)
    asyncio.create_task(_enrich_igdb(retry_failed=True))
    return {"status": "started"}


@app.post("/api/sgdb-refresh", status_code=202)
async def sgdb_refresh(force: bool = False, *, admin: dict = Depends(require_admin)):
    """
    Re-run SteamGridDB enrichment. By default only fills in games that don't
    have a cover yet; pass ?force=true to re-fetch every cover from scratch
    (e.g. after a change to which SGDB asset type is preferred).
    """
    asyncio.create_task(_enrich_sgdb(retry_failed=True, force=force))
    return {"status": "started"}


async def _sgdb_art_for(client, headers: dict, base: str, game_id: int) -> dict:
    """Fetch all SGDB asset classes for a game: Heroes + Grids (landscape covers),
    vertical Grids 600x900 (portrait thumbs) and Icons (square game icons)."""
    heroes: list[str] = []
    hr = await client.get(f"{base}/heroes/game/{game_id}", headers=headers, params={"limit": 8})
    if hr.status_code == 200 and hr.json().get("data"):
        heroes = [h["url"] for h in hr.json()["data"]]

    grids: list[str] = []
    for dims in ("460x215", "920x430"):
        gr = await client.get(
            f"{base}/grids/game/{game_id}",
            headers=headers,
            params={"dimensions": dims, "limit": 6},
        )
        if gr.status_code == 200 and gr.json().get("data"):
            grids.extend(g["url"] for g in gr.json()["data"])

    verticals: list[str] = []
    vr = await client.get(
        f"{base}/grids/game/{game_id}",
        headers=headers,
        params={"dimensions": "600x900", "limit": 6},
    )
    if vr.status_code == 200 and vr.json().get("data"):
        verticals = [g["url"] for g in vr.json()["data"]]

    icons: list[str] = []
    ir = await client.get(f"{base}/icons/game/{game_id}", headers=headers, params={"limit": 8})
    if ir.status_code == 200 and ir.json().get("data"):
        icons = [i["url"] for i in ir.json()["data"]]

    return {"heroes": heroes, "grids": grids, "verticals": verticals, "icons": icons}


@app.get("/api/sgdb-search")
async def sgdb_search(q: str, _user: dict = Depends(require_user)):
    """
    Search SteamGridDB by name or numeric game ID. Returns Heroes (wide banner
    art, no logo — best for full-bleed covers), landscape Grids, vertical
    600x900 Grids (portrait thumbs) and Icons (square game icons), so the UI
    can offer per-field art pickers.
    """
    if not config.SGDB_API_KEY:
        return {"error": "SGDB not configured"}
    import httpx
    headers = {"Authorization": f"Bearer {config.SGDB_API_KEY}"}
    base = "https://www.steamgriddb.com/api/v2"
    async with httpx.AsyncClient(timeout=15) as client:
        # If query is a numeric ID, fetch art directly
        if q.strip().isdigit():
            game_id = int(q.strip())
            art = await _sgdb_art_for(client, headers, base, game_id)
            return {"games": [{"id": game_id, "name": f"Game ID {game_id}", **art}]}

        resp = await client.get(f"{base}/search/autocomplete/{q}", headers=headers)
        if resp.status_code != 200:
            return {"games": []}
        games = resp.json().get("data") or []
        results = []
        for game in games[:5]:
            art = await _sgdb_art_for(client, headers, base, game["id"])
            results.append({"id": game["id"], "name": game["name"], **art})
        return {"games": results}


@app.post("/api/sgdb-set")
async def sgdb_set(platform_game_id: int, url: str, _user: dict = Depends(require_user)):
    """Manually set the SGDB cover URL for a game."""
    pool = await db.get_pool()
    async with pool.connection() as conn:
        await db.set_sgdb_cover(conn, platform_game_id, url)
    return {"status": "ok"}


@app.post("/api/art-set")
async def art_set(platform_game_id: int, field: str, url: str, _user: dict = Depends(require_user)):
    """
    Set or reset a per-game art override: field is 'cover', 'portrait' or 'icon'.
    An empty url resets to the automatic default (cover keeps the historic ''
    marker; portrait/icon store NULL so the COALESCE read fallback applies).
    Same pattern as /api/sgdb-set, generalized to all three art fields.
    """
    if field not in db.ART_FIELDS:
        raise HTTPException(status_code=400, detail="field must be 'cover', 'portrait' or 'icon'")
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="url must be empty (reset) or an http(s) URL")
    pool = await db.get_pool()
    async with pool.connection() as conn:
        game_id = await db.set_game_art(conn, platform_game_id, field, url)
    if game_id is None:
        raise HTTPException(status_code=404, detail="game not found")
    return {"status": "ok"}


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
