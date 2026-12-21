"""Leaderboard, shared-game and per-game comparison routes."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.db import get_pool
from app.db.leaderboard import get_game_comparison, get_leaderboard, get_shared_games
from app.deps import get_client_factory, require_user
from app.http import HttpClientFactory
from app.guide_links import _maybe_schedule_guide_refresh
from app.schemas.leaderboard import GameComparison, LeaderboardResponse, SharedGamesResponse

router = APIRouter()


@router.get("/api/leaderboard", response_model=LeaderboardResponse)
async def leaderboard(
    platform: str | None = None,
    window: str | None = None,
    user: dict = Depends(require_user),
):
    """
    `window`: "week" or "month" scopes achievist_points/achievements_unlocked
    to unlocks in that trailing period; anything else (including omitted)
    means all-time. games_played/games_completed are always all-time (see
    get_leaderboard's docstring).
    """
    since = None
    if window == "week":
        since = datetime.now(timezone.utc) - timedelta(days=7)
    elif window == "month":
        since = datetime.now(timezone.utc) - timedelta(days=30)

    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_leaderboard(conn, user["id"], platform=platform, since=since)
    return {"entries": rows, "you_share": user["share_stats"]}


@router.get("/api/leaderboard/games", response_model=SharedGamesResponse)
async def leaderboard_games(platform: str | None = None, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_shared_games(conn, user["id"], platform=platform)
    return {"games": rows, "you_share": user["share_stats"]}


@router.get("/api/leaderboard/games/{platform_game_id}/compare", response_model=GameComparison)
async def compare_game_achievements(platform_game_id: int, user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    pool = await get_pool()
    async with pool.connection() as conn:
        await _maybe_schedule_guide_refresh(conn, platform_game_id, client_factory)
        result = await get_game_comparison(conn, user["id"], platform_game_id)
    if not result:
        raise HTTPException(status_code=404, detail="Game not found in your library")
    return result
