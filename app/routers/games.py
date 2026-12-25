"""Library routes: the game list, one game's detail/achievements, and grouping.

The static /api/games/* paths are declared before /api/games/{platform_game_id}
on purpose — Starlette matches in registration order, and the parameterized
route would otherwise swallow them (asserted in tests/test_route_inventory.py).
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app import guide_links
from app.db import get_pool
from app.db.queries.achievements import search_achievements
from app.db.queries.games import (
    get_game_detail,
    get_game_points_total,
    get_game_rarity_summary,
    get_psn_consoles,
    list_game_achievements,
)
from app.deps import require_admin, require_user
from app.schemas.games import (
    AchievementSearchResponse,
    DismissGroupingResponse,
    GameAchievement,
    GameDetail,
    GamesResponse,
    GroupResponse,
    GroupingSuggestionsResponse,
    ImportExophaseCatalogResponse,
    PsnConsolesResponse,
    RefreshGuideLinksResponse,
    UngroupResponse,
)
from app.services import ServiceError
from app.services import games as games_service

router = APIRouter()


@router.get("/api/games", response_model=GamesResponse)
async def games(
    sort: str = Query("recent", pattern="^(completion|recent|playtime|name|fastest)$"),
    platform: str | None = None,
    console: str | None = None,
    search: str | None = None,
    completion: str | None = Query(None, pattern="^(completed|in_progress|not_started)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    user: dict = Depends(require_user),
):
    return await games_service.get_games_page(
        user,
        sort=sort, platform=platform, console=console, search=search,
        completion=completion, page=page, page_size=page_size,
    )


@router.get("/api/psn/consoles", response_model=PsnConsolesResponse)
async def psn_consoles(user: dict = Depends(require_user)):
    """Distinct individual PSN console tokens (PS5/PS4/PSVITA/PS3) across the user's games."""
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_psn_consoles(conn, user["id"])
    return {"consoles": [r["console"] for r in rows]}


@router.get("/api/achievements/search", response_model=AchievementSearchResponse)
async def achievements_search(
    q: str | None = None,
    rarity: str | None = Query(None, pattern="^(Legendary|Epic|Rare|Uncommon|Common)$"),
    platform: str | None = None,
    unlocked: str | None = Query(None, pattern="^(true|false)$"),
    sort: str = Query("rarity", pattern="^(rarity|name|points|unlocked_at)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=200),
    user: dict = Depends(require_user),
):
    """Search achievements across the whole library, not just within one game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        total, rows = await search_achievements(
            conn, user["id"],
            q=q, rarity=rarity, platform=platform, unlocked=unlocked,
            sort=sort, page=page, page_size=page_size,
        )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "achievements": [dict(r) for r in rows],
    }


@router.post("/api/games/group", response_model=GroupResponse)
async def group_games_endpoint(ids: list[int] = Query(...), _user: dict = Depends(require_user)):
    """Link platform entries into one canonical game (one deck in the library)."""
    try:
        return await games_service.group_games(_user["id"], ids)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.post("/api/games/ungroup", response_model=UngroupResponse)
async def ungroup_games_endpoint(ids: list[int] = Query(...), _user: dict = Depends(require_user)):
    """Detach platform entries from their canonical game."""
    try:
        return await games_service.ungroup_games(_user["id"], ids)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.get("/api/games/grouping-suggestions", response_model=GroupingSuggestionsResponse)
async def grouping_suggestions(user: dict = Depends(require_user)):
    """Clusters of the user's platform entries that look like the same game."""
    try:
        return await games_service.grouping_suggestions(user["id"])
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.post("/api/games/grouping-suggestions/dismiss", response_model=DismissGroupingResponse)
async def dismiss_grouping_suggestion(ids: list[int] = Query(...), _user: dict = Depends(require_user)):
    """Remember, for this user, that these entries are not the same game."""
    try:
        return await games_service.dismiss_grouping_suggestion(_user["id"], ids)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.get("/api/games/{platform_game_id}", response_model=GameDetail)
async def game_detail(platform_game_id: int, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        row = await get_game_detail(conn, user["id"], platform_game_id)
        if not row:
            raise HTTPException(status_code=404, detail="Game not found")
        rarity_summary = await get_game_rarity_summary(conn, platform_game_id, row["linked_account_id"])
        points_total = await get_game_points_total(conn, platform_game_id, row["linked_account_id"])
    if not row:
        raise HTTPException(status_code=404, detail="Game not found")
    result = dict(row)
    result["rarity_summary"] = [dict(r) for r in rarity_summary]
    result["total_points"] = points_total
    return result


@router.post("/api/games/{platform_game_id}/refresh-guide-links", response_model=RefreshGuideLinksResponse)
async def refresh_guide_links(platform_game_id: int, user: dict = Depends(require_user)):
    """
    Force an immediate re-scrape, bypassing the 30-day cache — for when a
    slug override/fix ships after a game was already marked checked (see
    clear_guide_links), or the site's page has visibly changed. Runs
    synchronously (unlike the passive on-view scrape) since this is an
    explicit user action expecting a result.
    """
    try:
        return await games_service.refresh_guide_links(platform_game_id)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.get("/api/games/{platform_game_id}/achievements", response_model=list[GameAchievement])
async def game_achievements(platform_game_id: int, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        await guide_links.maybe_schedule_guide_refresh(conn, platform_game_id)
        rows = await list_game_achievements(conn, user["id"], platform_game_id)
    return [dict(r) for r in rows]


@router.post("/api/games/{platform_game_id}/import-exophase-catalog", response_model=ImportExophaseCatalogResponse)
async def import_exophase_catalog(
    platform_game_id: int, payload: dict | None = None, admin: dict = Depends(require_admin),
):
    """
    Backfill the full locked+unlocked achievement catalog (with icons) for
    one Xbox 360 game, scraped directly from Exophase's public game page.

    Xbox's legacy v1 achievements API has no "list everything, locked or
    not" call, so native sync only ever creates a row for an achievement
    it's confirmed earned — a title can be stuck showing only a handful of
    achievements out of its real total until this runs. Optional body
    {"alt_title": str} — the game's own name is tried first; pass this if
    that doesn't match Exophase's listing for it (e.g. a name that differs
    slightly from Xbox's own).
    """
    try:
        return await games_service.import_exophase_catalog(
            platform_game_id, alt_title=(payload or {}).get("alt_title"),
        )
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)
