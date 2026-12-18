"""Statistics, milestones, chase list and activity routes."""

import logging

from datetime import date

from fastapi import APIRouter, Depends

from app import milestones as milestones_def
from app.db import get_pool
from app.db.statistics import (
    get_activity_feed,
    get_activity_heatmap,
    get_activity_playtime_total,
    get_chase_list,
    get_milestone_totals,
    get_statistics_best_day,
    get_statistics_best_month,
    get_statistics_completion_dist,
    get_statistics_daily_max,
    get_statistics_general,
    get_statistics_monthly_max,
    get_statistics_on_this_day,
    get_statistics_platform_earned,
    get_statistics_platform_games,
    get_statistics_points_progression,
    get_statistics_progression,
    get_statistics_rarity,
    get_statistics_streak,
    list_milestone_mastered,
    list_milestone_unlocks,
)
from app.db.users import list_visible_users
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

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/statistics", response_model=Stats)
async def statistics(user: dict = Depends(require_user)):
    pool = await get_pool()
    try:
        async with pool.connection() as conn:
            general = await get_statistics_general(conn, user["id"])

            daily_max = await get_statistics_daily_max(conn, user["id"])

            monthly_max = await get_statistics_monthly_max(conn, user["id"])

            rarity_rows = await get_statistics_rarity(conn, user["id"])

            completion_dist = await get_statistics_completion_dist(conn, user["id"])

            platform_rows = await get_statistics_platform_earned(conn, user["id"])

            progression = await get_statistics_progression(conn, user["id"])

            points_progression = await get_statistics_points_progression(conn, user["id"])

            on_this_day_rows = await get_statistics_on_this_day(conn, user["id"])

            best_day_row = await get_statistics_best_day(conn, user["id"])

            best_month_row = await get_statistics_best_month(conn, user["id"])

            streak_row = await get_statistics_streak(conn, user["id"])

        cum, total = [], 0
        for r in progression:
            total += r["cnt"]
            cum.append({"month": r["month"], "cnt": r["cnt"], "total": total})

        pts_cum, pts_total = [], 0
        for r in points_progression:
            pts_total += r["pts"]
            pts_cum.append({"month": r["month"], "cnt": r["pts"], "total": pts_total})

        years = sorted({r["month"].year for r in progression}, reverse=True)

        today = date.today()
        on_this_day = [
            {
                "years_ago": today.year - r["unlocked_at"].year,
                "unlocked_at": r["unlocked_at"],
                "achievement_name": r["ach_name"],
                "icon_url": r["ach_icon"],
                "game_name": r["game_name"],
                "platform": r["platform"],
            }
            for r in on_this_day_rows
        ]

        bracket_order = ["0%", "1-25%", "26-50%", "51-75%", "76-99%", "100%"]
        dist_map = {r["bracket"]: r["cnt"] for r in completion_dist}

        # Coercion (None -> 0 on the SUM/ROUND aggregates, NUMERIC -> float,
        # date/datetime serialization) is owned by the response model, not
        # by hand here.
        return {
            "general": {
                "unlocked":           general["unlocked"],
                "locked":             general["locked"],
                "games_total":        general["games_total"],
                "mastered":           general["mastered"],
                "finished":           general["finished"],
                "avg_completion":     general["avg_completion"],
                "absolute_completion": general["absolute_completion"],
                "active_games":       general["active_games"],
                "untouched_games":    general["untouched_games"],
                "daily_max":          daily_max["cnt"] if daily_max else 0,
                "monthly_max":        monthly_max["cnt"] if monthly_max else 0,
                "best_day":           best_day_row["day"] if best_day_row else None,
                "best_month":         best_month_row["month"] if best_month_row else None,
                "best_month_cnt":     best_month_row["cnt"] if best_month_row else 0,
                "best_streak_days":   streak_row["days"] if streak_row else 0,
                "best_streak_start":  streak_row["start"] if streak_row else None,
                "best_streak_end":    streak_row["finish"] if streak_row else None,
            },
            "rarity": [{"tier": r["tier"], "cnt": r["cnt"]} for r in rarity_rows],
            "completion_dist": [{"bracket": b, "cnt": dist_map.get(b, 0)} for b in bracket_order],
            "platforms": [{"platform": r["platform"], "earned": r["earned"]} for r in platform_rows],
            "progression": cum,
            "points_progression": pts_cum,
            "progression_years": years,
            "on_this_day": on_this_day,
        }
    except Exception:
        log.exception("statistics endpoint failed")
        raise


_ACHIEVEMENT_TIERS = dict(milestones_def.ACHIEVEMENT_MILESTONES)
_MASTERED_TIERS = dict(milestones_def.MASTERED_MILESTONES)
_ACHIEVEMENT_MILESTONES = [t for t, _ in milestones_def.ACHIEVEMENT_MILESTONES]
_MASTERED_MILESTONES = [t for t, _ in milestones_def.MASTERED_MILESTONES]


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
    pool = await get_pool()
    async with pool.connection() as conn:
        totals = await get_milestone_totals(conn, user["id"])
        unlocked_total = int(totals["unlocked"] or 0)
        mastered_total = int(totals["mastered"] or 0)

        ach_reached = [m for m in _ACHIEVEMENT_MILESTONES if m <= unlocked_total]
        mastered_reached = [m for m in _MASTERED_MILESTONES if m <= mastered_total]

        ach_rows = []
        if ach_reached:
            ach_rows = await list_milestone_unlocks(conn, user["id"], ach_reached)

        mastered_rows = []
        if mastered_reached:
            mastered_rows = await list_milestone_mastered(conn, user["id"], mastered_reached)

    def _next(thresholds: list[int], current: int, tiers: dict[int, str], points) -> dict | None:
        upcoming = next((m for m in thresholds if m > current), None)
        if upcoming is None:
            return None
        return {
            "threshold": upcoming,
            "current": current,
            "remaining": upcoming - current,
            "tier": tiers[upcoming],
            "points": points(upcoming),
        }

    ach_detail = {int(r["n"]): r for r in ach_rows}
    mastered_detail = {int(r["n"]): r for r in mastered_rows}

    def _base(threshold: int, row: dict | None, date_field: str, tier: str, points: int) -> dict:
        """Common shape for both milestone kinds; `row` is None when the
        crossing point couldn't be pinned to a specific timestamped unlock."""
        reached_at = row[date_field] if row else None
        return {
            "threshold": threshold,
            "tier": tier,
            "points": points,
            "reached_at": reached_at,
            "game_name": row["game_name"] if row else None,
            "platform": row["platform"] if row else None,
            "icon_url": row["icon_url"] if row else None,
        }

    def _achievement_entry(threshold: int) -> dict:
        row = ach_detail.get(threshold)
        entry = _base(
            threshold, row, "unlocked_at", _ACHIEVEMENT_TIERS[threshold],
            milestones_def.achievement_milestone_points(threshold),
        )
        entry["achievement_name"] = row["achievement_name"] if row else None
        return entry

    def _mastered_entry(threshold: int) -> dict:
        return _base(
            threshold, mastered_detail.get(threshold), "reached_at",
            _MASTERED_TIERS[threshold], milestones_def.mastered_milestone_points(threshold),
        )

    achievements = [_achievement_entry(m) for m in reversed(ach_reached)]
    mastered = [_mastered_entry(m) for m in reversed(mastered_reached)]
    return {
        "achievements": {
            "reached": achievements,
            "next": _next(
                _ACHIEVEMENT_MILESTONES, unlocked_total, _ACHIEVEMENT_TIERS,
                milestones_def.achievement_milestone_points,
            ),
            "points_earned": sum(m["points"] for m in achievements),
        },
        "mastered": {
            "reached": mastered,
            "next": _next(
                _MASTERED_MILESTONES, mastered_total, _MASTERED_TIERS,
                milestones_def.mastered_milestone_points,
            ),
            "points_earned": sum(m["points"] for m in mastered),
        },
    }


# How many of the most-recently-played games to draw the chase list from —
# keeps it actionable (games you're actually in the middle of) rather than
# surfacing the rarest achievement in the whole library, which could be
# sitting in something last touched years ago.
_CHASE_RECENT_GAMES = 5
# A game with a huge locked list (an achievement-farm title with thousands of
# near-0%-rarity entries) would otherwise fill every slot on rarity alone, so
# each game contributes at most this many.
_CHASE_PER_GAME = 2
_CHASE_TOTAL = 8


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
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_chase_list(
            conn, user["id"], _CHASE_RECENT_GAMES, _CHASE_PER_GAME, _CHASE_TOTAL,
        )
    return [dict(r) for r in rows]


@router.get("/api/activity", response_model=Activity)
async def activity(user: dict = Depends(require_user)):
    """Unlock heatmap, streaks, total playtime, and a recent-activity feed."""
    from datetime import date, timedelta

    pool = await get_pool()
    async with pool.connection() as conn:
        heatmap_rows = await get_activity_heatmap(conn, user["id"])
        playtime_row = await get_activity_playtime_total(conn, user["id"])
        feed_rows = await get_activity_feed(conn, user["id"])

    # Streaks from distinct unlock days.
    days = sorted({r["day"] for r in heatmap_rows})
    day_set = set(days)
    longest = cur = 0
    prev = None
    for d in days:
        cur = cur + 1 if (prev and (d - prev).days == 1) else 1
        longest = max(longest, cur)
        prev = d
    # Current streak: consecutive days ending today or yesterday.
    current = 0
    probe = date.today()
    if probe not in day_set and (probe - timedelta(days=1)) in day_set:
        probe = probe - timedelta(days=1)
    while probe in day_set:
        current += 1
        probe -= timedelta(days=1)

    return {
        "heatmap": [{"day": r["day"], "count": r["cnt"]} for r in heatmap_rows],
        "current_streak": current,
        "longest_streak": longest,
        "total_playtime_minutes": playtime_row["total"],
        "feed": [
            {
                "platform_game_id": r["platform_game_id"],
                "name": r["name"],
                "platform": r["platform"],
                "cover_url": r["sgdb_cover_url"] or r["igdb_cover_url"] or r["icon_url"],
                "day": r["day"],
                "count": r["cnt"],
                "icons": r["icons"] or [],
            }
            for r in feed_rows
        ],
    }


@router.get("/api/statistics/platform/{platform}", response_model=list[PlatformGameStats])
async def statistics_platform(platform: str, user: dict = Depends(require_user)):
    """Top games by completion for a platform, for the drilldown modal."""
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_statistics_platform_games(conn, user["id"], platform)
    return [dict(r) for r in rows]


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
    pool = await get_pool()
    async with pool.connection() as conn:
        visible = await list_visible_users(conn, user["id"])
    visible_map = {u["id"]: u for u in visible}

    events = sync_service.events_for(visible_map.keys())
    if since:
        events = [e for e in events if e["unlocked_at"] > since]
    events = events[-30:]

    enriched = []
    for e in events:
        u = visible_map[e["user_id"]]
        enriched.append({
            **e,
            "username": u["username"],
            "display_name": u["display_name"],
            "avatar_url": u["avatar_url"],
            "is_you": e["user_id"] == user["id"],
        })
    return {"events": enriched, "you_share": user["share_stats"]}
