"""Admin enrichment tools: HLTB, IGDB/SteamGridDB lookups and Exophase icons.

Every route here is admin-only. The heavy lifting lives in app/jobs.py (the
enrichment passes), app/services/enrichment.py (the manual icon import) and
app/platforms/ (the scrapers); this module only exposes the triggers and
parses their payloads.
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import get_pool
from app.db.repositories.admin import clear_exophase_icons
from app.deps import require_admin, require_user
from app.jobs import (
    enrich_exophase_360_icons,
    kick_job,
)
from app.schemas.admin import (
    ExophaseImportIconsResponse,
    HltbTestResult,
    SgdbSearchResponse,
)
from app.schemas.common import StatusOk, SyncTriggerResponse
from app.services import ServiceError
from app.services import admin as admin_service
from app.services import enrichment as enrichment_service

router = APIRouter()


@router.get("/api/hltb-test", response_model=HltbTestResult)
async def hltb_test(name: str = Query(...), admin: dict = Depends(require_admin)):
    """Test HLTB search for a game name. Use to verify the library works."""
    try:
        return await admin_service.hltb_test(name)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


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
    await admin_service.refresh_hltb()
    return {"status": "started"}


@router.post("/api/igdb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def igdb_refresh(platform: str | None = None, *, admin: dict = Depends(require_admin)):
    """Re-run IGDB enrichment across all platforms, including previously
    failed (-1) lookups. ?platform=xbox only resets that platform's failed
    (-1) IDs back to "not tried yet" first — the retry sweep itself is not
    platform-scoped."""
    await admin_service.refresh_igdb(platform)
    return {"status": "started"}


@router.post("/api/sgdb-refresh", status_code=202, response_model=SyncTriggerResponse)
async def sgdb_refresh(force: bool = False, *, admin: dict = Depends(require_admin)):
    """
    Re-run SteamGridDB enrichment. By default only fills in games that don't
    have a cover yet; pass ?force=true to re-fetch every cover from scratch
    (e.g. after a change to which SGDB asset type is preferred).
    """
    await admin_service.refresh_sgdb(force)
    return {"status": "started"}


@router.get("/api/sgdb-search", response_model=SgdbSearchResponse)
async def sgdb_search(q: str, _user: dict = Depends(require_user)):
    """
    Search SteamGridDB by name or numeric game ID. Returns Heroes (wide banner
    art, no logo — best for full-bleed covers), landscape Grids, vertical
    600x900 Grids (portrait thumbs) and Icons (square game icons), so the UI
    can offer per-field art pickers.
    """
    try:
        return await admin_service.sgdb_search(q)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.post("/api/sgdb-set", response_model=StatusOk)
async def sgdb_set(platform_game_id: int, url: str, _user: dict = Depends(require_user)):
    """Manually set the SGDB cover URL for a game."""
    await admin_service.set_sgdb_cover(platform_game_id, url)
    return {"status": "ok"}


@router.post("/api/art-set", response_model=StatusOk)
async def art_set(platform_game_id: int, field: str, url: str, _user: dict = Depends(require_user)):
    """
    Set or reset a per-game art override: field is 'cover', 'portrait' or 'icon'.
    An empty url resets to the automatic default (cover keeps the historic ''
    marker; portrait/icon store NULL so the COALESCE read fallback applies).
    Same pattern as /api/sgdb-set, generalized to all three art fields.
    """
    try:
        await admin_service.set_game_art(platform_game_id, field, url)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)
    return {"status": "ok"}
