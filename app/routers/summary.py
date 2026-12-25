"""Dashboard summary route."""

from fastapi import APIRouter, Depends

from app.db import get_pool
from app.db.queries.summary import get_summary_by_platform, get_summary_last_syncs, get_summary_totals
from app.deps import require_user
from app.schemas.summary import Summary

router = APIRouter()


@router.get("/api/summary", response_model=Summary)
async def summary(user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        row = await get_summary_totals(conn, user["id"])
        by_platform = await get_summary_by_platform(conn, user["id"])
        last_synced = await get_summary_last_syncs(conn, user["id"])
    last_synced_map = {r["platform"]: r["last_sync"] for r in last_synced}
    platform_list = [
        {**dict(r), "last_sync": last_synced_map.get(r["platform"])}
        for r in by_platform
    ]
    max_playtime = max((p["total_playtime_minutes"] or 0 for p in platform_list), default=0)
    for p in platform_list:
        p["most_played"] = (p["total_playtime_minutes"] or 0) == max_playtime and max_playtime > 0
    # Coercion (None -> 0 on the SUM totals, datetime serialization) is owned
    # by the response model, not by hand here.
    return {
        "total_games": row["total_games"],
        "total_earned": row["total_earned"],
        "total_possible": row["total_possible"],
        "overall_pct": row["overall_pct"],
        "perfect_games": row["perfect_games"],
        "by_platform": platform_list,
    }
