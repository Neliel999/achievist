"""Admin enrichment tools: HLTB, IGDB/SteamGridDB lookups and Exophase icons.

Every route here is admin-only. The heavy lifting lives in app/jobs.py (the
enrichment passes), app/services/enrichment.py (the manual icon import) and
app/platforms/ (the scrapers); this module only exposes the triggers and
parses their payloads.
"""

import logging

from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Query

from app import config, hltb as hltb_names
from app.db import get_pool
from app.db.repositories.admin import (
    clear_exophase_icons,
    clear_hltb,
    reset_failed_igdb_ids,
)
from app.db.repositories.art import ART_FIELDS, set_game_art, set_sgdb_cover
from app.deps import require_admin, require_user
from app.http import make_client
from app.jobs import (
    enrich_exophase_360_icons,
    enrich_hltb,
    enrich_igdb,
    enrich_sgdb,
    kick_job,
)
from app.schemas.admin import (
    ExophaseImportIconsResponse,
    HltbTestResult,
    SgdbSearchResponse,
)
from app.schemas.common import StatusOk, SyncTriggerResponse
from app.services import ServiceError
from app.services import enrichment as enrichment_service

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
async def exophase_refresh(admin: dict = Depends(require_admin)):
    """Clear all Exophase-sourced icons and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await clear_exophase_icons(conn)
    kick_job("exophase_360_icons", enrich_exophase_360_icons)
    return {"status": "started"}


@router.post("/api/exophase-import-icons", response_model=ExophaseImportIconsResponse)
async def exophase_import_icons(payload: dict, admin: dict = Depends(require_admin)):
    """
    Accept a JSON body {game_name: str, icons: {achievement_name: icon_url}}
    and update matching achievements in the DB.
    """
    game_name = payload.get("game_name", "")
    icons: dict = payload.get("icons") or {}
    if not game_name or not icons:
        raise HTTPException(status_code=400, detail="game_name and icons required")
    try:
        return await enrichment_service.import_exophase_icons(game_name, icons)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.post("/api/hltb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def hltb_refresh(admin: dict = Depends(require_admin)):
    """Reset all HLTB data and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await clear_hltb(conn)
    kick_job("hltb", enrich_hltb)
    return {"status": "started"}


@router.post("/api/igdb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def igdb_refresh(platform: str | None = None, *, admin: dict = Depends(require_admin)):
    """Re-run IGDB enrichment across all platforms, including previously
    failed (-1) lookups. ?platform=xbox only resets that platform's failed
    (-1) IDs back to "not tried yet" first — the retry sweep itself is not
    platform-scoped."""
    pool = await get_pool()
    if platform:
        async with pool.connection() as conn:
            await reset_failed_igdb_ids(conn, platform)
        log.info("Reset failed IGDB lookups for platform=%s", platform)
    kick_job("igdb", partial(enrich_igdb, retry_failed=True))
    return {"status": "started"}


@router.post("/api/sgdb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def sgdb_refresh(force: bool = False, *, admin: dict = Depends(require_admin)):
    """
    Re-run SteamGridDB enrichment. By default only fills in games that don't
    have a cover yet; pass ?force=true to re-fetch every cover from scratch
    (e.g. after a change to which SGDB asset type is preferred).
    """
    kick_job("sgdb", partial(enrich_sgdb, retry_failed=True, force=force))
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
async def sgdb_search(q: str, _user: dict = Depends(require_user)):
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
    async with make_client(timeout=15) as client:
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
