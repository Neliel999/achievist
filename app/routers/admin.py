"""Admin enrichment tools: HLTB, IGDB/SteamGridDB lookups and Exophase icons.

Every route here is admin-only. The heavy lifting lives in app/jobs.py (the
enrichment passes) and app/platforms/ (the scrapers); this module only exposes
the manual re-run triggers.
"""

import logging

from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Query

from app import config, hltb as hltb_names
from app.db import get_pool
from app.db.achievements import (
    list_game_achievement_ids,
    set_achievement_icon,
    upsert_achievement,
    upsert_user_achievement,
)
from app.db.admin import (
    clear_exophase_icons,
    clear_hltb,
    get_xbox_game_id_by_name,
    list_achievements_of_xbox_game_name,
    list_xbox_platform_games,
    reset_failed_igdb_ids,
)
from app.db.art import ART_FIELDS, set_game_art, set_sgdb_cover
from app.db.games import list_xbox_owner_ids
from app.deps import get_client_factory, require_admin, require_user
from app.http import HttpClientFactory
from app.jobs import (
    _enrich_exophase_360_icons,
    _enrich_hltb,
    _enrich_igdb,
    _enrich_sgdb,
    kick_job,
)
from app.schemas.admin import (
    ExophaseImportIconsResponse,
    HltbTestResult,
    SgdbSearchResponse,
)
from app.schemas.common import StatusOk, SyncTriggerResponse

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/hltb-test", response_model=HltbTestResult)
async def hltb_test(name: str = Query(...), admin: dict = Depends(require_admin)):
    """Test HLTB search for a game name. Use to verify the library works."""
    from howlongtobeatpy import HowLongToBeat
    query = hltb_names.clean_name(name)
    try:
        results = await HowLongToBeat(0.0).async_search(query)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))
    if not results:
        raise HTTPException(status_code=404, detail=f"no results for '{name}' (searched '{query}')")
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


@router.post("/api/exophase-refresh", status_code=202, response_model=SyncTriggerResponse)
async def exophase_refresh(admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """Clear all Exophase-sourced icons and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await clear_exophase_icons(conn)
    kick_job("exophase_360_icons", partial(_enrich_exophase_360_icons, client_factory=client_factory))
    return {"status": "started"}


@router.post("/api/exophase-import-icons", response_model=ExophaseImportIconsResponse)
async def exophase_import_icons(payload: dict, admin: dict = Depends(require_admin)):
    """
    Accept a JSON body {game_name: str, icons: {achievement_name: icon_url}}
    and update matching achievements in the DB.
    """
    from app.platforms.exophase import _to_slug

    game_name = payload.get("game_name", "")
    icons: dict = payload.get("icons") or {}
    if not game_name or not icons:
        raise HTTPException(status_code=400, detail="game_name and icons required")

    pool = await get_pool()
    matched = None
    async with pool.connection() as conn:
        rows = await list_achievements_of_xbox_game_name(conn, game_name)

    if not rows:
        # Try slug match, then prefix match (e.g. DB "Guitar Hero III" vs Exophase "Guitar Hero III: Legends of Rock")
        async with pool.connection() as conn:
            all_games = await list_xbox_platform_games(conn)
        db_slug = _to_slug(game_name)
        matched = next((g for g in all_games if _to_slug(g["name"]) == db_slug), None)
        if not matched:
            matched = next((g for g in all_games if db_slug.startswith(_to_slug(g["name"]) + "-") or _to_slug(g["name"]).startswith(db_slug + "-")), None)
        if not matched:
            raise HTTPException(status_code=404, detail=f"No xbox game found matching '{game_name}'")
        async with pool.connection() as conn:
            rows = await list_game_achievement_ids(conn, matched["id"])

    updated = 0
    created = 0
    slug_icons = {_to_slug(k): v for k, v in icons.items()}

    # Determine platform_game_id for potential inserts
    async with pool.connection() as conn:
        pg_row = await get_xbox_game_id_by_name(conn, game_name)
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
        owner_ids = (await list_xbox_owner_ids(conn, pg_id)) if pg_id else []

    async with pool.connection() as conn:
        existing_slugs = {_to_slug(ach["name"]) for ach in rows}
        for ach in rows:
            icon_url = slug_icons.get(_to_slug(ach["name"]))
            if icon_url:
                await set_achievement_icon(conn, ach["id"], icon_url)
                updated += 1

        # Create achievements that don't exist in DB yet
        if pg_id and owner_ids:
            for name, icon_url in icons.items():
                slug = _to_slug(name)
                if slug not in existing_slugs:
                    synth_id = f"exo-{slug}"
                    ach_id = await upsert_achievement(
                        conn, pg_id, synth_id, name, None, icon_url, None, None
                    )
                    for linked_id in owner_ids:
                        await upsert_user_achievement(conn, linked_id, ach_id, False, None)
                    created += 1

    return {"game_name": game_name, "achievements_found": len(rows), "icons_updated": updated, "achievements_created": created}


@router.post("/api/hltb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def hltb_refresh(admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """Reset all HLTB data and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await clear_hltb(conn)
    kick_job("hltb", partial(_enrich_hltb, client_factory=client_factory))
    return {"status": "started"}


@router.post("/api/igdb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def igdb_refresh(platform: str | None = None, *, admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """Re-run IGDB enrichment across all platforms, including previously
    failed (-1) lookups. ?platform=xbox only resets that platform's failed
    (-1) IDs back to "not tried yet" first — the retry sweep itself is not
    platform-scoped."""
    pool = await get_pool()
    if platform:
        async with pool.connection() as conn:
            await reset_failed_igdb_ids(conn, platform)
        log.info("Reset failed IGDB lookups for platform=%s", platform)
    kick_job("igdb", partial(_enrich_igdb, retry_failed=True, client_factory=client_factory))
    return {"status": "started"}


@router.post("/api/sgdb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def sgdb_refresh(force: bool = False, *, admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """
    Re-run SteamGridDB enrichment. By default only fills in games that don't
    have a cover yet; pass ?force=true to re-fetch every cover from scratch
    (e.g. after a change to which SGDB asset type is preferred).
    """
    kick_job("sgdb", partial(_enrich_sgdb, retry_failed=True, force=force, client_factory=client_factory))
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


@router.get("/api/sgdb-search", response_model=SgdbSearchResponse)
async def sgdb_search(q: str, _user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """
    Search SteamGridDB by name or numeric game ID. Returns Heroes (wide banner
    art, no logo — best for full-bleed covers), landscape Grids, vertical
    600x900 Grids (portrait thumbs) and Icons (square game icons), so the UI
    can offer per-field art pickers.
    """
    if not config.SGDB_API_KEY:
        raise HTTPException(status_code=500, detail="SGDB not configured")
    headers = {"Authorization": f"Bearer {config.SGDB_API_KEY}"}
    base = "https://www.steamgriddb.com/api/v2"
    async with client_factory.create() as client:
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


@router.post("/api/sgdb-set", response_model=StatusOk)
async def sgdb_set(platform_game_id: int, url: str, _user: dict = Depends(require_user)):
    """Manually set the SGDB cover URL for a game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await set_sgdb_cover(conn, platform_game_id, url)
    return {"status": "ok"}


@router.post("/api/art-set", response_model=StatusOk)
async def art_set(platform_game_id: int, field: str, url: str, _user: dict = Depends(require_user)):
    """
    Set or reset a per-game art override: field is 'cover', 'portrait' or 'icon'.
    An empty url resets to the automatic default (cover keeps the historic ''
    marker; portrait/icon store NULL so the COALESCE read fallback applies).
    Same pattern as /api/sgdb-set, generalized to all three art fields.
    """
    if field not in ART_FIELDS:
        raise HTTPException(status_code=400, detail="field must be 'cover', 'portrait' or 'icon'")
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="url must be empty (reset) or an http(s) URL")
    pool = await get_pool()
    async with pool.connection() as conn:
        game_id = await set_game_art(conn, platform_game_id, field, url)
    if game_id is None:
        raise HTTPException(status_code=404, detail="game not found")
    return {"status": "ok"}
