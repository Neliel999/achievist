"""Statistics page, milestones, chase list and the activity feed."""

from app.db import _fetch, _fetchrow


async def get_statistics_general(conn, user_id: int) -> dict:
    """Lifetime totals and records for the statistics tiles."""
    return await _fetchrow(
        conn,
        """
        SELECT
            SUM(ug.earned_achievements)                                          AS unlocked,
            SUM(ug.total_achievements - ug.earned_achievements)                  AS locked,
            COUNT(*)                                                             AS games_total,
            -- see /api/summary's perfect_games: >= catches pre-clamp rows
            COUNT(*) FILTER (WHERE ug.completion_pct >= 100)                    AS mastered,
            COUNT(*) FILTER (WHERE ug.completion_pct >= 80 AND ug.completion_pct < 100) AS finished,
            ROUND(AVG(ug.completion_pct), 1)                                    AS avg_completion,
            ROUND(SUM(ug.earned_achievements)::numeric
                  / NULLIF(SUM(ug.total_achievements), 0) * 100, 2)             AS absolute_completion,
            COUNT(*) FILTER (WHERE ug.earned_achievements > 0)                  AS active_games,
            COUNT(*) FILTER (WHERE ug.earned_achievements = 0)                  AS untouched_games
        FROM user_games ug
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        WHERE ug.total_achievements > 0
        """,
        user_id,
    )


async def get_statistics_daily_max(conn, user_id: int) -> dict | None:
    """Best day by unlock count."""
    return await _fetchrow(
        conn,
        """
        SELECT COUNT(*) AS cnt
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY ua.unlocked_at::date
        ORDER BY cnt DESC LIMIT 1
        """,
        user_id,
    )


async def get_statistics_monthly_max(conn, user_id: int) -> dict | None:
    """Best month by unlock count."""
    return await _fetchrow(
        conn,
        """
        SELECT COUNT(*) AS cnt
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY DATE_TRUNC('month', ua.unlocked_at)
        ORDER BY cnt DESC LIMIT 1
        """,
        user_id,
    )


async def get_statistics_rarity(conn, user_id: int) -> list[dict]:
    """Unlocked-achievement counts per rarity tier, rarest tier first."""
    return await _fetch(
        conn,
        """
        SELECT tier, COUNT(*) AS cnt
        FROM (
            SELECT
                CASE
                    WHEN a.rarity_pct <= 1  THEN 'Legendary'
                    WHEN a.rarity_pct <= 5  THEN 'Epic'
                    WHEN a.rarity_pct <= 20 THEN 'Rare'
                    WHEN a.rarity_pct <= 50 THEN 'Uncommon'
                    ELSE 'Common'
                END AS tier,
                a.rarity_pct
            FROM user_achievements ua
            JOIN achievements a ON a.id = ua.achievement_id
            JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
            WHERE ua.unlocked = true AND a.rarity_pct IS NOT NULL
        ) sub
        GROUP BY tier
        ORDER BY MIN(rarity_pct)
        """,
        user_id,
    )


async def get_statistics_completion_dist(conn, user_id: int) -> list[dict]:
    """How many of the user's games sit in each completion bracket."""
    return await _fetch(
        conn,
        """
        SELECT bracket, COUNT(*) AS cnt
        FROM (
            SELECT
                -- Bands are cut on the *rounded* percentage so every
                -- label is literally true of the games under it. The
                -- labels used to share their endpoints (25 was claimed
                -- by both of the first two), and since completion_pct
                -- carries one decimal place, whole-number labels only
                -- line up with the data once it is rounded: a game on
                -- 25.4 belongs under the first band, not the second.
                --
                -- The outer two bands deliberately stay on the raw
                -- value. Zero has to mean nothing earned at all, and
                -- 0.4 is progress even though it rounds down to it;
                -- likewise a hundred has to mean actually finished, and
                -- 99.6 is not, even though it rounds up to it.
                --
                -- (Note for editors: this whole string is passed
                -- through psycopg parameter interpolation, so a literal
                -- percent sign has to be doubled even inside a comment.
                -- Easier to write these in words.)
                CASE
                    WHEN ug.completion_pct = 0                THEN '0%%'
                    WHEN ROUND(ug.completion_pct) <= 25       THEN '1-25%%'
                    WHEN ROUND(ug.completion_pct) <= 50       THEN '26-50%%'
                    WHEN ROUND(ug.completion_pct) <= 75       THEN '51-75%%'
                    WHEN ug.completion_pct < 100              THEN '76-99%%'
                    ELSE '100%%'
                END AS bracket
            FROM user_games ug
            JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
            WHERE ug.total_achievements > 0
        ) sub
        GROUP BY bracket
        """,
        user_id,
    )


async def get_statistics_platform_earned(conn, user_id: int) -> list[dict]:
    """Achievements earned per platform."""
    return await _fetch(
        conn,
        """
        SELECT pg.platform, SUM(ug.earned_achievements) AS earned
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        GROUP BY pg.platform
        """,
        user_id,
    )


async def get_statistics_progression(conn, user_id: int) -> list[dict]:
    """Unlocks per month, oldest first."""
    return await _fetch(
        conn,
        """
        SELECT DATE_TRUNC('month', ua.unlocked_at)::date AS month, COUNT(*) AS cnt
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY DATE_TRUNC('month', ua.unlocked_at)::date
        ORDER BY DATE_TRUNC('month', ua.unlocked_at)::date
        """,
        user_id,
    )


async def get_statistics_points_progression(conn, user_id: int) -> list[dict]:
    """Achievist points earned per month, oldest first."""
    return await _fetch(
        conn,
        """
        SELECT DATE_TRUNC('month', ua.unlocked_at)::date AS month,
               COALESCE(SUM(a.points), 0) AS pts
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY DATE_TRUNC('month', ua.unlocked_at)::date
        ORDER BY DATE_TRUNC('month', ua.unlocked_at)::date
        """,
        user_id,
    )


async def get_statistics_on_this_day(conn, user_id: int) -> list[dict]:
    """Achievements unlocked on today's month/day in earlier years."""
    return await _fetch(
        conn,
        """
        SELECT ua.unlocked_at AS unlocked_at, a.name AS ach_name, a.icon_url AS ach_icon,
               pg.name AS game_name, pg.platform AS platform
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        JOIN platform_games pg ON pg.id = a.platform_game_id
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
          AND EXTRACT(MONTH FROM ua.unlocked_at) = EXTRACT(MONTH FROM CURRENT_DATE)
          AND EXTRACT(DAY FROM ua.unlocked_at) = EXTRACT(DAY FROM CURRENT_DATE)
          AND ua.unlocked_at::date <> CURRENT_DATE
        ORDER BY ua.unlocked_at DESC
        """,
        user_id,
    )


async def get_statistics_best_day(conn, user_id: int) -> dict | None:
    """The single day with the most unlocks, with its count."""
    return await _fetchrow(
        conn,
        """
        SELECT ua.unlocked_at::date AS day, COUNT(*) AS cnt
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY ua.unlocked_at::date
        ORDER BY cnt DESC LIMIT 1
        """,
        user_id,
    )


async def get_statistics_best_month(conn, user_id: int) -> dict | None:
    """The single month with the most unlocks, with its count."""
    return await _fetchrow(
        conn,
        """
        SELECT DATE_TRUNC('month', ua.unlocked_at)::date AS month, COUNT(*) AS cnt
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY DATE_TRUNC('month', ua.unlocked_at)::date
        ORDER BY cnt DESC LIMIT 1
        """,
        user_id,
    )


async def get_statistics_streak(conn, user_id: int) -> dict | None:
    """Longest run of consecutive days with at least one unlock."""
    return await _fetchrow(
        conn,
        """
        WITH daily AS (
            SELECT DISTINCT ua.unlocked_at::date AS day
            FROM user_achievements ua
            JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
            WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        ),
        grouped AS (
            SELECT day, day - (ROW_NUMBER() OVER (ORDER BY day))::int AS grp
            FROM daily
        ),
        streaks AS (
            SELECT MIN(day) AS start, MAX(day) AS finish,
                   COUNT(*) AS days
            FROM grouped GROUP BY grp
        )
        SELECT start, finish, days FROM streaks ORDER BY days DESC LIMIT 1
        """,
        user_id,
    )


async def get_statistics_platform_games(conn, user_id: int, platform: str) -> list[dict]:
    """Top games by completion on one platform, for the drilldown modal."""
    return await _fetch(
        conn,
        """
        SELECT pg.id AS platform_game_id,
               CASE WHEN pg.platform = 'ubisoft' THEN COALESCE(ig.name, pg.name) ELSE pg.name END AS name,
               COALESCE(pg.icon_url_override, pg.icon_url) AS icon_url,
               COALESCE(pg.portrait_cover_url, ig.cover_url) AS igdb_cover_url, pg.platform_app_id,
               ug.earned_achievements, ug.total_achievements, ug.completion_pct
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        LEFT JOIN igdb_games ig ON ig.id = pg.igdb_id AND pg.igdb_id > 0
        WHERE pg.platform = %s AND ug.total_achievements > 0
        ORDER BY ug.earned_achievements DESC
        LIMIT 50
        """,
        user_id, platform,
    )


async def get_milestone_totals(conn, user_id: int) -> dict:
    """The two counters the milestones panel compares its thresholds against."""
    return await _fetchrow(
        conn,
        """
        SELECT
            COALESCE(SUM(ug.earned_achievements), 0)              AS unlocked,
            COUNT(*) FILTER (WHERE ug.completion_pct >= 100)      AS mastered
        FROM user_games ug
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        WHERE ug.total_achievements > 0
        """,
        user_id,
    )


async def list_milestone_unlocks(conn, user_id: int, thresholds: list[int]) -> list[dict]:
    """The nth unlocked achievements, for the requested milestone thresholds."""
    return await _fetch(
        conn,
        """
        WITH ordered AS (
            SELECT ROW_NUMBER() OVER (ORDER BY ua.unlocked_at, ua.achievement_id) AS n,
                   a.name        AS achievement_name,
                   a.icon_url    AS icon_url,
                   pg.name       AS game_name,
                   pg.platform   AS platform,
                   ua.unlocked_at
            FROM user_achievements ua
            JOIN achievements a ON a.id = ua.achievement_id
            JOIN platform_games pg ON pg.id = a.platform_game_id
            JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
            WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        )
        SELECT * FROM ordered WHERE n = ANY(%s)
        """,
        user_id, thresholds,
    )


async def list_milestone_mastered(conn, user_id: int, thresholds: list[int]) -> list[dict]:
    """The nth mastered games, for the requested milestone thresholds."""
    return await _fetch(
        conn,
        """
        WITH mastered AS (
            SELECT pg.id            AS platform_game_id,
                   pg.name          AS game_name,
                   pg.platform      AS platform,
                   COALESCE(pg.icon_url_override, pg.icon_url) AS icon_url,
                   MAX(ua.unlocked_at) AS reached_at
            FROM user_games ug
            JOIN platform_games pg ON pg.id = ug.platform_game_id
            JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
            JOIN achievements a ON a.platform_game_id = pg.id
            JOIN user_achievements ua
              ON ua.achievement_id = a.id
             AND ua.linked_account_id = ug.linked_account_id
            WHERE ug.completion_pct >= 100
              AND ug.total_achievements > 0
              AND ua.unlocked = true
              AND ua.unlocked_at IS NOT NULL
            GROUP BY pg.id, pg.name, pg.platform, pg.icon_url
        ), ranked AS (
            -- A game is "mastered" as of its final unlock, so that
            -- timestamp is what orders one mastered game against the
            -- next; platform_game_id only breaks ties.
            SELECT ROW_NUMBER() OVER (ORDER BY reached_at, platform_game_id) AS n, *
            FROM mastered
        )
        SELECT * FROM ranked WHERE n = ANY(%s)
        """,
        user_id, thresholds,
    )


async def get_chase_list(conn, user_id: int, recent_games: int, per_game: int, total: int) -> list[dict]:
    """The rarest achievements still locked in the most recently played games."""
    return await _fetch(
        conn,
        """
        WITH recent AS (
            SELECT ug.platform_game_id,
                   ug.linked_account_id,
                   pg.name     AS game_name,
                   pg.platform AS platform
            FROM user_games ug
            JOIN platform_games pg ON pg.id = ug.platform_game_id
            JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
            WHERE ug.last_played_at IS NOT NULL
              AND ug.total_achievements > 0
              AND ug.earned_achievements < ug.total_achievements
            ORDER BY ug.last_played_at DESC, ug.platform_game_id
            LIMIT %s
        ),
        ranked AS (
            SELECT r.platform_game_id,
                   r.game_name,
                   r.platform,
                   a.platform_ach_id,
                   a.name,
                   a.icon_url,
                   a.rarity_pct,
                   ROW_NUMBER() OVER (
                       PARTITION BY r.platform_game_id
                       ORDER BY a.rarity_pct ASC, a.id
                   ) AS rn
            FROM recent r
            JOIN achievements a ON a.platform_game_id = r.platform_game_id
            -- LEFT JOIN, not INNER: a platform can list an achievement the
            -- user has no row for at all, which is as locked as it gets.
            LEFT JOIN user_achievements ua
                   ON ua.achievement_id = a.id
                  AND ua.linked_account_id = r.linked_account_id
            WHERE a.rarity_pct IS NOT NULL
              AND (ua.unlocked IS NULL OR ua.unlocked = FALSE)
        )
        SELECT platform_game_id, game_name, platform,
               platform_ach_id, name, icon_url, rarity_pct
        FROM ranked
        WHERE rn <= %s
        ORDER BY rarity_pct ASC, platform_game_id
        LIMIT %s
        """,
        user_id, recent_games, per_game, total,
    )


async def get_activity_heatmap(conn, user_id: int) -> list[dict]:
    """Unlock count per day over the last 53 weeks, oldest first."""
    return await _fetch(
        conn,
        """
        SELECT ua.unlocked_at::date AS day, COUNT(*) AS cnt
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
          AND ua.unlocked_at >= now() - interval '53 weeks'
        GROUP BY ua.unlocked_at::date
        ORDER BY day
        """,
        user_id,
    )


async def get_activity_playtime_total(conn, user_id: int) -> dict:
    """Total playtime across every game the user owns."""
    return await _fetchrow(
        conn,
        "SELECT COALESCE(SUM(ug.playtime_minutes), 0) AS total FROM user_games ug "
        "JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s",
        user_id,
    )


async def get_activity_feed(conn, user_id: int) -> list[dict]:
    """The 40 most recent days with unlocks, newest first, with sample icons."""
    return await _fetch(
        conn,
        """
        SELECT pg.id AS platform_game_id, pg.name, pg.platform,
               COALESCE(pg.icon_url_override, pg.icon_url) AS icon_url, pg.sgdb_cover_url, COALESCE(pg.portrait_cover_url, ig.cover_url) AS igdb_cover_url,
               ua.unlocked_at::date AS day,
               COUNT(*) AS cnt,
               (array_remove(array_agg(a.icon_url ORDER BY ua.unlocked_at DESC), NULL))[1:6] AS icons
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        JOIN platform_games pg ON pg.id = a.platform_game_id
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        LEFT JOIN igdb_games ig ON ig.id = pg.igdb_id AND pg.igdb_id > 0
        WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
        GROUP BY pg.id, pg.name, pg.platform, pg.icon_url, pg.sgdb_cover_url,
                 ig.cover_url, ua.unlocked_at::date
        ORDER BY ua.unlocked_at::date DESC, cnt DESC
        LIMIT 40
        """,
        user_id,
    )


async def recent_family_unlocks(conn, user_ids: list[int], since, limit: int) -> list[dict]:
    """Newest unlocked achievements across the given users with unlocked_at >= since.

    The /api/activity/family feed reads an in-memory ring buffer that only
    lives for the process and caps at a few hundred events — fine for toast
    polling, useless for a "last N days" panel. This reads user_achievements
    directly, so a time window is exact and survives restarts.
    """
    return await _fetch(
        conn,
        """
        SELECT la.user_id, ua.unlocked_at, pg.name AS game_name, pg.platform,
               pg.id AS platform_game_id, a.name AS achievement_name, a.icon_url, a.points
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        JOIN platform_games pg ON pg.id = a.platform_game_id
        JOIN linked_accounts la ON la.id = ua.linked_account_id
        WHERE la.user_id = ANY(%s) AND ua.unlocked = TRUE AND ua.unlocked_at >= %s
        ORDER BY ua.unlocked_at DESC
        LIMIT %s
        """,
        user_ids,
        since,
        limit,
    )
