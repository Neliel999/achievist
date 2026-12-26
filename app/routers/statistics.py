"""Statistics, milestones, chase list and activity routes.

Thin HTTP layer: each handler parses its query parameters and delegates to
app.services.statistics, which owns the queries and the response shaping
(see app/services/__init__.py).
"""

from fastapi import APIRouter, Depends

from app.deps import get_sync_service, require_user
from app.sync import SyncService
from app.schemas.statistics import (
    Activity,
    ChaseListItem,
    FamilyActivityResponse,
    MilestonesResponse,
    PlatformGameStats,
    Stats,
)
from app.services import statistics as statistics_service

router = APIRouter()


@router.get("/api/statistics", response_model=Stats)
async def statistics(user: dict = Depends(require_user)):
    return await statistics_service.get_statistics(user)


@router.get("/api/milestones", response_model=MilestonesResponse)
async def milestones(user: dict = Depends(require_user)):
    """
    Round-number landmarks in a user's history — their 1000th achievement,
    their 10th mastered game — plus how far off the next one is.

    Which milestones count as reached is decided by the same totals the
    Statistics tiles show (the platform-reported per-game counters), so the
    two panels can't contradict each other. Naming the *specific* achievement
    or game that crossed a milestone is a separate, best-effort lookup: it can
    only order unlocks that carry a timestamp, and some platforms don't give
    one. A milestone with no nameable crossing point is still reported as
    reached, just without the detail — better a bare "1000 achievements" than
    silently pretending it never happened.
    """
    return await statistics_service.get_milestones(user)


@router.get("/api/chase-list", response_model=list[ChaseListItem])
async def chase_list(user: dict = Depends(require_user)):
    """
    The rarest achievements still locked in whatever you've been playing.

    This started life in the browser: fetch the recent games, then fetch every
    achievement of each one and whittle them down client-side. That meant the
    landing page downloaded a game's entire achievement list — hundreds of
    kilobytes for a big title, and megabytes across a few of them — to show
    eight rows. Ranking and capping in SQL returns only the rows displayed.
    """
    return await statistics_service.get_chase_list(user)


@router.get("/api/activity", response_model=Activity)
async def activity(user: dict = Depends(require_user)):
    """Unlock heatmap, streaks, total playtime, and a recent-activity feed."""
    return await statistics_service.get_activity(user)


@router.get("/api/statistics/platform/{platform}", response_model=list[PlatformGameStats])
async def statistics_platform(platform: str, user: dict = Depends(require_user)):
    """Top games by completion for a platform, for the drilldown modal."""
    return await statistics_service.get_platform_game_stats(user, platform)


@router.get("/api/activity/family", response_model=FamilyActivityResponse)
async def family_activity(
    since: str = "",
    user: dict = Depends(require_user),
    sync_service: SyncService = Depends(get_sync_service),
):
    """
    Like /api/unlocks/recent, but across every family member who has opted
    in via share_stats (plus the requester themself, always) — same
    privacy gate as the leaderboard endpoints. Each event is annotated
    with who unlocked it so the frontend can render "Kiddo just unlocked…"
    alongside your own unlocks.
    """
    return await statistics_service.get_family_activity(user, sync_service, since)
