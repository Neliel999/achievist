"""Home-page summary tiles: totals, per-platform rows, last syncs."""

from app.db import _fetch, _fetchrow


async def get_summary_totals(conn, user_id: int) -> dict:
    """Lifetime totals across every game the user owns, plus a count of the
    games at 100%."""
    return await _fetchrow(
        conn,
        """
        SELECT
            COUNT(DISTINCT ug.platform_game_id)     AS total_games,
            SUM(ug.earned_achievements)              AS total_earned,
            SUM(ug.total_achievements)               AS total_possible,
            CASE WHEN SUM(ug.total_achievements) > 0
                 THEN ROUND(SUM(ug.earned_achievements)::numeric
                      / SUM(ug.total_achievements) * 100, 1)
                 ELSE 0 END                          AS overall_pct,
            -- >= rather than = so rows written before completion_pct was
            -- clamped (see db.upsert_user_game) still count; they only
            -- self-heal on the game's next sync.
            COUNT(*) FILTER (WHERE ug.completion_pct >= 100) AS perfect_games
        FROM user_games ug
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        WHERE la.user_id = %s
        """,
        user_id,
    )


async def get_summary_by_platform(conn, user_id: int) -> list[dict]:
    """Per-platform game counts, achievements and playtime for one user."""
    return await _fetch(
        conn,
        """
        SELECT
            pg.platform,
            COUNT(*)                                 AS games,
            SUM(ug.earned_achievements)              AS earned,
            SUM(ug.total_achievements)               AS possible,
            CASE WHEN SUM(ug.total_achievements) > 0
                 THEN ROUND(SUM(ug.earned_achievements)::numeric
                      / SUM(ug.total_achievements) * 100, 1)
                 ELSE 0 END                          AS pct,
            SUM(ug.playtime_minutes)                 AS total_playtime_minutes
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        WHERE la.user_id = %s
        GROUP BY pg.platform
        """,
        user_id,
    )


async def get_summary_last_syncs(conn, user_id: int) -> list[dict]:
    """Last successful sync time per platform for one user's accounts."""
    return await _fetch(
        conn,
        """
        SELECT sr.platform, MAX(sr.finished_at) AS last_sync
        FROM sync_runs sr
        JOIN linked_accounts la ON la.id = sr.linked_account_id
        WHERE sr.status = 'ok' AND la.user_id = %s
        GROUP BY sr.platform
        """,
        user_id,
    )
