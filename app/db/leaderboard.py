"""Achievist Points leaderboard, shared games and game comparison."""

from app import milestones
from app.db import _fetch, _fetchrow


_ACH_MILESTONE_VALUES = milestones.sql_points_values(milestones.achievement_point_pairs())
_MASTERED_MILESTONE_VALUES = milestones.sql_points_values(milestones.mastered_point_pairs())


# Points-per-rarity-tier for "Achievist Points" — a platform-agnostic score
# so the leaderboard isn't just whoever plays the platform with the
# biggest native point scale (Gamerscore vs. RA points vs. none at all for
# Steam). Tier boundaries mirror frontend/src/lib/rarity.ts exactly.
async def get_leaderboard(
    conn, requesting_user_id: int, platform: str | None = None, since=None,
) -> list[dict]:
    """
    Achievist Points + raw stats per user who has opted in via
    users.share_stats — plus the requesting user themself even if they
    haven't opted in, so they can always see their own row.

    achievist_points is the headline score: rarity-weighted unlock points
    plus the awards for milestones passed. milestone_points is returned
    alongside it as its own column so the total stays explainable — you can
    always see how much of a score came from landmarks rather than grinding.

    `platform` scopes every stat (points, unlocked, games played/completed,
    milestone points) to that one platform. `since` scopes
    achievements_unlocked/achievist_points to unlocks on or after that
    timestamp (a "this week / this month" view) — games_played,
    games_completed and milestone_points stay all-time even then, since
    user_games has no per-unlock timestamp to window by.

    That last point is why milestone awards are only folded into
    achievist_points on the all-time view: they can't be attributed to a
    week or a month, so adding an all-time figure to a windowed unlock total
    would swamp it and leave the window meaning nothing.
    """
    return await _fetch(
        conn,
        f"""
        WITH ach_stats AS (
            SELECT
                la.user_id,
                COUNT(*) AS achievements_unlocked,
                SUM(
                    CASE
                        WHEN a.rarity_pct IS NULL  THEN 15
                        WHEN a.rarity_pct <= 1     THEN 200
                        WHEN a.rarity_pct <= 5     THEN 100
                        WHEN a.rarity_pct <= 20    THEN 50
                        WHEN a.rarity_pct <= 50    THEN 25
                        ELSE 10
                    END
                ) AS achievist_points
            FROM user_achievements ua
            JOIN linked_accounts la ON la.id = ua.linked_account_id
            JOIN achievements a ON a.id = ua.achievement_id
            JOIN platform_games pg ON pg.id = a.platform_game_id
            WHERE ua.unlocked = true
              AND (%s::text IS NULL OR pg.platform = %s)
              AND (%s::timestamptz IS NULL OR ua.unlocked_at >= %s)
            GROUP BY la.user_id
        ),
        game_stats AS (
            SELECT
                la.user_id,
                COUNT(DISTINCT ug.platform_game_id) AS games_played,
                COUNT(DISTINCT ug.platform_game_id) FILTER (
                    WHERE ug.total_achievements > 0 AND ug.completion_pct >= 100
                ) AS games_completed,
                COALESCE(SUM(ug.earned_achievements) FILTER (
                    WHERE ug.total_achievements > 0
                ), 0) AS total_earned
            FROM user_games ug
            JOIN linked_accounts la ON la.id = ug.linked_account_id
            JOIN platform_games pg ON pg.id = ug.platform_game_id
            WHERE %s::text IS NULL OR pg.platform = %s
            GROUP BY la.user_id
        ),
        milestone_stats AS (
            -- Points from every milestone a user has passed. Derived from
            -- their current totals rather than from unlock history, so it
            -- needs no per-milestone timestamps here; that also means it is
            -- always all-time, like games_played/games_completed and for the
            -- same reason.
            SELECT
                g.user_id,
                COALESCE((
                    SELECT SUM(m.points)
                    FROM (VALUES {_ACH_MILESTONE_VALUES}) AS m(threshold, points)
                    WHERE m.threshold <= g.total_earned
                ), 0) + COALESCE((
                    SELECT SUM(m.points)
                    FROM (VALUES {_MASTERED_MILESTONE_VALUES}) AS m(threshold, points)
                    WHERE m.threshold <= g.games_completed
                ), 0) AS milestone_points
            FROM game_stats g
        )
        SELECT
            u.id AS user_id,
            u.username,
            u.display_name,
            u.avatar_url,
            -- Milestone awards are part of the headline score, but only on the
            -- all-time view: they can't be scoped to a week or a month (see
            -- milestone_stats), so adding an all-time figure to a windowed
            -- unlock total would swamp it and stop the window meaning anything.
            COALESCE(ach.achievist_points, 0) + CASE
                WHEN %s::timestamptz IS NULL THEN COALESCE(ms.milestone_points, 0)
                ELSE 0
            END AS achievist_points,
            COALESCE(ach.achievements_unlocked, 0) AS achievements_unlocked,
            COALESCE(g.games_played, 0) AS games_played,
            COALESCE(g.games_completed, 0) AS games_completed,
            COALESCE(ms.milestone_points, 0) AS milestone_points
        FROM users u
        LEFT JOIN ach_stats ach ON ach.user_id = u.id
        LEFT JOIN game_stats g ON g.user_id = u.id
        LEFT JOIN milestone_stats ms ON ms.user_id = u.id
        WHERE u.share_stats = true OR u.id = %s
        ORDER BY achievist_points DESC
        """,
        platform, platform, since, since, platform, platform, since, requesting_user_id,
    )


async def get_shared_games(conn, requesting_user_id: int, platform: str | None = None) -> list[dict]:
    """
    Games owned by two or more "visible" users (opted-in via share_stats,
    plus the requester themself), each with every visible owner's progress
    on it — for a family "who's ahead on this one" comparison. Matched by
    platform_game_id (same platform + same app id), not igdb_id, since
    igdb_id isn't populated for every game and an exact platform-game match
    is unambiguous; cross-platform copies of the same game (e.g. Steam vs.
    Xbox) show as separate rows.

    Each player also carries last_played_at, and the game row a
    last_activity (the max across owners), so the frontend can offer a
    "most recently played" sort alongside completion-gap/alphabetical.
    """
    return await _fetch(
        conn,
        """
        WITH visible AS (
            SELECT id FROM users WHERE share_stats = true OR id = %s
        ),
        per_user_game AS (
            SELECT
                ug.platform_game_id,
                la.user_id,
                u.username,
                u.display_name,
                u.avatar_url,
                ug.earned_achievements,
                ug.total_achievements,
                ug.completion_pct,
                ug.last_played_at
            FROM user_games ug
            JOIN linked_accounts la ON la.id = ug.linked_account_id
            JOIN visible v ON v.id = la.user_id
            JOIN users u ON u.id = la.user_id
        )
        SELECT
            pg.id AS platform_game_id,
            pg.platform,
            pg.name,
            COALESCE(pg.icon_url_override, pg.icon_url) AS icon_url,
            pg.sgdb_cover_url,
            MAX(pug.last_played_at) AS last_activity,
            json_agg(
                json_build_object(
                    'user_id', pug.user_id,
                    'username', pug.username,
                    'display_name', pug.display_name,
                    'avatar_url', pug.avatar_url,
                    'earned', pug.earned_achievements,
                    'total', pug.total_achievements,
                    'completion_pct', pug.completion_pct,
                    'last_played_at', pug.last_played_at
                ) ORDER BY pug.completion_pct DESC NULLS LAST
            ) AS players
        FROM per_user_game pug
        JOIN platform_games pg ON pg.id = pug.platform_game_id
        WHERE %s::text IS NULL OR pg.platform = %s
        GROUP BY pg.id, pg.platform, pg.name, pg.icon_url, pg.sgdb_cover_url
        HAVING COUNT(DISTINCT pug.user_id) >= 2
        ORDER BY pg.name
        """,
        requesting_user_id, platform, platform,
    )


async def get_game_comparison(conn, requesting_user_id: int, platform_game_id: int) -> dict | None:
    """
    Achievement-by-achievement comparison for one game, across every
    "visible" user (opted-in via share_stats, plus the requester) who owns
    it. Returns None if the requester themself doesn't own this game — a
    comparison of a game you don't have makes no sense, and doubles as an
    access check so a user_id can't be used to snoop on games they've never
    touched.
    """
    game = await _fetchrow(
        conn,
        "SELECT id, platform, name, COALESCE(icon_url_override, icon_url) AS icon_url, sgdb_cover_url, guide_url FROM platform_games WHERE id = %s",
        platform_game_id,
    )
    if not game:
        return None

    owners = await _fetch(
        conn,
        """
        SELECT DISTINCT la.user_id, u.username, u.display_name, u.avatar_url
        FROM user_games ug
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        JOIN users u ON u.id = la.user_id
        WHERE ug.platform_game_id = %s AND (u.share_stats = true OR u.id = %s)
        ORDER BY la.user_id
        """,
        platform_game_id, requesting_user_id,
    )
    if not any(o["user_id"] == requesting_user_id for o in owners):
        return None

    achievements = await _fetch(
        conn,
        """
        SELECT
            a.id, a.platform_ach_id, a.name, a.description, a.icon_url,
            a.points, a.rarity_pct, a.guide_url,
            json_agg(
                json_build_object(
                    'user_id', o.user_id,
                    'unlocked', COALESCE(ua.unlocked, false),
                    'unlocked_at', ua.unlocked_at
                ) ORDER BY o.user_id
            ) AS per_user
        FROM achievements a
        -- linked_account_id (not just user_id) here so a user with accounts
        -- on multiple platforms only matches their account *for this game's
        -- platform*, not any unlock rows from an unrelated platform account.
        CROSS JOIN (
            SELECT DISTINCT la.user_id, la.id AS linked_account_id
            FROM user_games ug
            JOIN linked_accounts la ON la.id = ug.linked_account_id
            JOIN users u ON u.id = la.user_id
            WHERE ug.platform_game_id = %s AND (u.share_stats = true OR u.id = %s)
        ) o
        LEFT JOIN user_achievements ua ON ua.achievement_id = a.id AND ua.linked_account_id = o.linked_account_id
        WHERE a.platform_game_id = %s
        GROUP BY a.id, a.platform_ach_id, a.name, a.description, a.icon_url, a.points, a.rarity_pct, a.guide_url
        ORDER BY a.rarity_pct ASC NULLS LAST, a.name
        """,
        platform_game_id, requesting_user_id, platform_game_id,
    )
    return {"game": game, "owners": owners, "achievements": achievements}
