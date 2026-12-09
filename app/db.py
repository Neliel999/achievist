import asyncio
from pathlib import Path

from psycopg_pool import AsyncConnectionPool
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import config, milestones

_pool: AsyncConnectionPool | None = None


async def get_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(
            config.DATABASE_URL,
            min_size=1,
            max_size=5,
            open=False,
            kwargs={"row_factory": dict_row},
        )
        await _pool.open()
    return _pool


async def apply_schema(pool: AsyncConnectionPool) -> None:
    schema = Path("schema.sql").read_text()
    async with pool.connection() as conn:
        await conn.execute(schema)


async def migrate_single_user_to_admin(pool: AsyncConnectionPool) -> str | None:
    """
    One-time migration for deployments that predate multi-user support: if
    there's pre-existing linked_accounts/profile data but no users yet,
    create an admin user, attach all existing data to it, and return the
    freshly generated password (only non-None the run this actually
    happens) so it can be surfaced to the operator via logs. A fresh install
    with no prior data returns None — first-run setup handles that case via
    the /api/setup endpoint instead.
    """
    from app.auth import hash_password
    import secrets

    async with pool.connection() as conn:
        existing = await _fetchrow(conn, "SELECT COUNT(*) AS n FROM users")
        if existing["n"] > 0:
            return None

        has_data = await _fetchrow(
            conn,
            "SELECT (EXISTS (SELECT 1 FROM linked_accounts) OR "
            "EXISTS (SELECT 1 FROM profile WHERE display_name IS NOT NULL OR avatar_url IS NOT NULL)) AS has_data"
        )
        if not has_data["has_data"]:
            return None

        profile_row = await _fetchrow(conn, "SELECT display_name, avatar_url FROM profile WHERE id = 1")
        password = secrets.token_urlsafe(12)
        user = await _fetchrow(
            conn,
            "INSERT INTO users (username, password_hash, display_name, avatar_url, is_admin) "
            "VALUES ('admin', %s, %s, %s, TRUE) RETURNING id",
            hash_password(password),
            profile_row["display_name"] if profile_row else None,
            profile_row["avatar_url"] if profile_row else None,
        )
        await conn.execute("UPDATE linked_accounts SET user_id = %s WHERE user_id IS NULL", (user["id"],))
        return password


# ── Users & sessions ──────────────────────────────────────────────────────

async def count_users(conn) -> int:
    row = await _fetchrow(conn, "SELECT COUNT(*) AS n FROM users")
    return row["n"]


async def create_user(
    conn, username: str, password_hash: str, display_name: str | None = None,
    avatar_url: str | None = None, is_admin: bool = False,
) -> dict:
    return await _fetchrow(
        conn,
        "INSERT INTO users (username, password_hash, display_name, avatar_url, is_admin) "
        "VALUES (%s, %s, %s, %s, %s) "
        "RETURNING id, username, display_name, avatar_url, is_admin, created_at",
        username, password_hash, display_name, avatar_url, is_admin,
    )


async def get_user_by_username(conn, username: str) -> dict | None:
    return await _fetchrow(conn, "SELECT * FROM users WHERE username = %s", username)


async def get_user_by_id(conn, user_id: int) -> dict | None:
    return await _fetchrow(conn, "SELECT * FROM users WHERE id = %s", user_id)


async def list_users(conn) -> list[dict]:
    return await _fetch(
        conn,
        "SELECT id, username, display_name, avatar_url, is_admin, share_stats, created_at FROM users ORDER BY id",
    )


async def list_visible_users(conn, requesting_user_id: int) -> list[dict]:
    """Users whose activity requesting_user_id may see: opted-in via share_stats, plus always themself."""
    return await _fetch(
        conn,
        "SELECT id, username, display_name, avatar_url FROM users WHERE share_stats = true OR id = %s",
        requesting_user_id,
    )


async def update_user_profile(
    conn, user_id: int, display_name: str | None, avatar_url: str | None, share_stats: bool,
    background_url: str | None = None,
) -> None:
    await conn.execute(
        "UPDATE users SET display_name = %s, avatar_url = %s, share_stats = %s, background_url = %s WHERE id = %s",
        (display_name, avatar_url, share_stats, background_url, user_id),
    )


async def update_user_password(conn, user_id: int, password_hash: str) -> None:
    await conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, user_id))


async def delete_user(conn, user_id: int) -> None:
    await conn.execute("DELETE FROM users WHERE id = %s", (user_id,))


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


# ── Summary ────────────────────────────────────────────────────────────────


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


async def get_user_export(conn, user_id: int) -> dict:
    """
    Everything one user would want in a personal backup — their connected
    accounts (excluding credentials, which have no business leaving the
    server), games, and unlocked achievements. Deliberately not a restorable
    dump: re-importing would mean re-creating rows in the shared
    platform_games/achievements catalog, which is out of scope for a
    self-service export. Full restore already exists at the admin level via
    pg_dump/pg_restore (see app/backup.py).
    """
    accounts = await _fetch(
        conn,
        """
        SELECT platform, external_id, display_name, status, last_synced_at, created_at
        FROM linked_accounts WHERE user_id = %s ORDER BY platform
        """,
        user_id,
    )
    games = await _fetch(
        conn,
        """
        SELECT pg.platform, pg.name, ug.playtime_minutes, ug.earned_achievements,
               ug.total_achievements, ug.completion_pct, ug.last_played_at
        FROM user_games ug
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        WHERE la.user_id = %s
        ORDER BY pg.platform, pg.name
        """,
        user_id,
    )
    achievements = await _fetch(
        conn,
        """
        SELECT pg.platform, pg.name AS game_name, a.name AS achievement_name,
               a.points, a.rarity_pct, ua.unlocked_at
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        JOIN platform_games pg ON pg.id = a.platform_game_id
        JOIN linked_accounts la ON la.id = ua.linked_account_id
        WHERE la.user_id = %s AND ua.unlocked = true
        ORDER BY ua.unlocked_at DESC NULLS LAST
        """,
        user_id,
    )
    return {"accounts": accounts, "games": games, "achievements": achievements}


async def create_session(conn, token: str, user_id: int, expires_at) -> None:
    await conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at) VALUES (%s, %s, %s)",
        (token, user_id, expires_at),
    )


async def get_session_user(conn, token: str) -> dict | None:
    return await _fetchrow(
        conn,
        "SELECT u.id, u.username, u.display_name, u.avatar_url, u.background_url, u.is_admin, u.share_stats "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token = %s AND s.expires_at > now()",
        token,
    )


async def delete_session(conn, token: str) -> None:
    await conn.execute("DELETE FROM sessions WHERE token = %s", (token,))


async def delete_expired_sessions(conn) -> int:
    """Purge sessions past their expiry, returning how many went.

    Nothing swept these before: rows were only ever deleted on an explicit
    logout, so every session that quietly expired stayed forever. Lookups
    already filter on expires_at, so the stale rows were harmless — just
    permanent. idx_sessions_expires makes this cheap.
    """
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM sessions WHERE expires_at <= now()")
        return cur.rowcount


async def _fetchrow(conn, query: str, *args):
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, args)
        return await cur.fetchone()


async def _fetch(conn, query: str, *args):
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, args)
        return await cur.fetchall()


async def upsert_linked_account(conn, user_id: int, platform: str, external_id: str) -> int:
    row = await _fetchrow(
        conn,
        """
        INSERT INTO linked_accounts (user_id, platform, external_id, display_name)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (user_id, platform, external_id) DO UPDATE SET enabled = TRUE
        RETURNING id
        """,
        user_id, platform, external_id, external_id,
    )
    return row["id"]


# ── Connected-account management ─────────────────────────────────────────────

async def list_accounts(conn, user_id: int) -> list[dict]:
    """Return this user's connected accounts with their credentials and status."""
    return await _fetch(
        conn,
        """
        SELECT id, platform, external_id, display_name, enabled,
               credentials, status, last_error, last_synced_at, created_at
        FROM linked_accounts
        WHERE user_id = %s
        ORDER BY platform, id
        """,
        user_id,
    )


async def list_all_accounts(conn) -> list[dict]:
    """
    Every connected account across every user, including which user owns
    it — used only by the background sync job (scheduled + "sync all"),
    never by a request handler acting on behalf of one logged-in user.
    """
    return await _fetch(
        conn,
        """
        SELECT id, user_id, platform, external_id, display_name, enabled,
               credentials, status, last_error, last_synced_at, created_at
        FROM linked_accounts
        ORDER BY platform, id
        """,
    )


async def get_account(conn, account_id: int, user_id: int) -> dict | None:
    """user_id is required so one user can't fetch/act on another's account by guessing its id."""
    return await _fetchrow(
        conn,
        """
        SELECT id, platform, external_id, display_name, enabled,
               credentials, status, last_error, last_synced_at, created_at
        FROM linked_accounts WHERE id = %s AND user_id = %s
        """,
        account_id, user_id,
    )


async def get_account_by_key(conn, user_id: int, platform: str, external_id: str) -> dict | None:
    return await _fetchrow(
        conn,
        "SELECT id, platform, external_id, credentials FROM linked_accounts "
        "WHERE user_id = %s AND platform = %s AND external_id = %s",
        user_id, platform, external_id,
    )


async def upsert_account(conn, user_id: int, platform: str, external_id: str,
                         credentials: dict, display_name: str | None = None) -> int:
    """Create or update a connected account, storing credentials as JSONB."""
    row = await _fetchrow(
        conn,
        """
        INSERT INTO linked_accounts (user_id, platform, external_id, display_name, credentials, enabled, status)
        VALUES (%s, %s, %s, %s, %s, TRUE, 'connected')
        ON CONFLICT (user_id, platform, external_id) DO UPDATE
            SET display_name = COALESCE(EXCLUDED.display_name, linked_accounts.display_name),
                credentials  = EXCLUDED.credentials,
                enabled      = TRUE,
                status       = 'connected',
                last_error   = NULL
        RETURNING id
        """,
        user_id, platform, external_id, display_name or external_id, Jsonb(credentials),
    )
    return row["id"]


async def set_account_status(conn, account_id: int, status: str,
                             last_error: str | None = None) -> None:
    await conn.execute(
        """
        UPDATE linked_accounts
           SET status = %s, last_error = %s,
               last_synced_at = CASE WHEN %s = 'connected' THEN now() ELSE last_synced_at END
         WHERE id = %s
        """,
        (status, last_error, status, account_id),
    )


async def delete_other_accounts_for_platform(conn, user_id: int, platform: str, keep_external_id: str) -> None:
    """
    This app supports one account per platform per user. If a reconnect
    resolves to a different external_id than before (e.g. Ubisoft/PSN
    re-resolving a username to a different profile id), drop the other
    row(s) for this platform instead of leaving them as invisible,
    error-counted orphans. Scoped to user_id so this can't touch another
    user's account for the same platform.
    """
    await conn.execute(
        "DELETE FROM linked_accounts WHERE user_id = %s AND platform = %s AND external_id != %s",
        (user_id, platform, keep_external_id),
    )


async def delete_account(conn, account_id: int, user_id: int) -> None:
    """Remove a connected account and its synced data (FK cascade handles children)."""
    await conn.execute("DELETE FROM linked_accounts WHERE id = %s AND user_id = %s", (account_id, user_id))


async def account_exists(conn, user_id: int, platform: str) -> bool:
    row = await _fetchrow(
        conn, "SELECT 1 AS x FROM linked_accounts WHERE user_id = %s AND platform = %s LIMIT 1",
        user_id, platform,
    )
    return row is not None


async def upsert_platform_game(conn, platform: str, platform_app_id: str, name: str,
                                icon_url: str | None, total_achievements: int,
                                store_id: str | None = None,
                                xbox_pfn: str | None = None,
                                is_360: bool | None = None,
                                psn_console: str | None = None) -> int:
    row = await _fetchrow(
        conn,
        """
        INSERT INTO platform_games (platform, platform_app_id, name, icon_url, total_achievements, store_id, xbox_pfn, is_360, psn_console)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (platform, platform_app_id) DO UPDATE
            SET name = EXCLUDED.name,
                icon_url = EXCLUDED.icon_url,
                total_achievements = EXCLUDED.total_achievements,
                store_id = COALESCE(platform_games.store_id, EXCLUDED.store_id),
                xbox_pfn = COALESCE(platform_games.xbox_pfn, EXCLUDED.xbox_pfn),
                is_360 = COALESCE(EXCLUDED.is_360, platform_games.is_360),
                psn_console = COALESCE(EXCLUDED.psn_console, platform_games.psn_console)
        RETURNING id
        """,
        platform, platform_app_id, name, icon_url, total_achievements, store_id, xbox_pfn, is_360, psn_console,
    )
    return row["id"]


async def upsert_user_game(conn, linked_account_id: int, platform_game_id: int,
                            playtime_minutes: int, earned: int, total: int,
                            last_played_at=None) -> None:
    # Clamped at 100 because a platform's own counters occasionally disagree
    # with each other and report more earned achievements than the game lists
    # as its total. A completion above 100% is meaningless to a reader, and it
    # used to fall outside *every* bucket downstream: the "mastered"/"perfect
    # games" counts tested `completion_pct = 100`, and the 80-99% "finished"
    # band excludes it too, so a game that was more than finished showed up as
    # neither. The raw earned/total counts are still stored as reported, so
    # oddly-counted games remain visible for what they are.
    pct = min(100, round(earned / total * 100, 1)) if total else 0
    await conn.execute(
        """
        INSERT INTO user_games
            (linked_account_id, platform_game_id, playtime_minutes,
             earned_achievements, total_achievements, completion_pct, last_played_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (linked_account_id, platform_game_id) DO UPDATE
            SET playtime_minutes      = EXCLUDED.playtime_minutes,
                earned_achievements   = EXCLUDED.earned_achievements,
                total_achievements    = EXCLUDED.total_achievements,
                completion_pct        = EXCLUDED.completion_pct,
                last_played_at        = EXCLUDED.last_played_at
        """,
        (linked_account_id, platform_game_id, playtime_minutes, earned, total, pct, last_played_at),
    )


async def upsert_achievement(conn, platform_game_id: int, platform_ach_id: str,
                              name: str, description: str | None,
                              icon_url: str | None, points: int | None,
                              rarity_pct: float | None) -> int:
    row = await _fetchrow(
        conn,
        """
        INSERT INTO achievements
            (platform_game_id, platform_ach_id, name, description, icon_url, points, rarity_pct)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (platform_game_id, platform_ach_id) DO UPDATE
            SET name        = EXCLUDED.name,
                description = EXCLUDED.description,
                icon_url    = EXCLUDED.icon_url,
                points      = EXCLUDED.points,
                rarity_pct  = EXCLUDED.rarity_pct
        RETURNING id
        """,
        platform_game_id, platform_ach_id, name, description, icon_url, points, rarity_pct,
    )
    return row["id"]


# ── TrueAchievements/TrueSteamAchievements guide links ──────────────────────

_GUIDE_REFRESH_INTERVAL = "30 days"


async def guide_links_need_refresh(conn, platform_game_id: int) -> bool:
    row = await _fetchrow(
        conn,
        "SELECT platform, guide_links_fetched_at FROM platform_games WHERE id = %s",
        platform_game_id,
    )
    if not row or row["platform"] not in ("steam", "xbox"):
        return False
    if row["guide_links_fetched_at"] is None:
        return True
    stale = await _fetchrow(
        conn,
        f"SELECT (guide_links_fetched_at < now() - interval '{_GUIDE_REFRESH_INTERVAL}') AS stale "
        "FROM platform_games WHERE id = %s",
        platform_game_id,
    )
    return bool(stale and stale["stale"])


async def list_achievement_names(conn, platform_game_id: int) -> list[dict]:
    return await _fetch(
        conn,
        "SELECT id, name FROM achievements WHERE platform_game_id = %s AND name IS NOT NULL",
        platform_game_id,
    )


async def list_unmatched_achievement_names(conn, platform_game_id: int, limit: int) -> list[dict]:
    """Achievements still missing a guide_url, oldest/lowest-id first, capped for quota-bounded lookups."""
    return await _fetch(
        conn,
        "SELECT id, name FROM achievements "
        "WHERE platform_game_id = %s AND name IS NOT NULL AND guide_url IS NULL "
        "ORDER BY id LIMIT %s",
        platform_game_id, limit,
    )


async def has_unmatched_achievements(conn, platform_game_id: int) -> bool:
    row = await _fetchrow(
        conn,
        "SELECT EXISTS (SELECT 1 FROM achievements WHERE platform_game_id = %s AND guide_url IS NULL) AS has_any",
        platform_game_id,
    )
    return bool(row and row["has_any"])


async def set_achievement_guide_urls(conn, mapping: dict[int, str]) -> None:
    for achievement_id, url in mapping.items():
        await conn.execute(
            "UPDATE achievements SET guide_url = %s WHERE id = %s", (url, achievement_id),
        )


async def mark_guide_links_fetched(conn, platform_game_id: int) -> None:
    await conn.execute(
        "UPDATE platform_games SET guide_links_fetched_at = now() WHERE id = %s",
        (platform_game_id,),
    )


async def clear_guide_links(conn, platform_game_id: int) -> None:
    """
    Force the next view to re-scrape immediately instead of waiting out the
    30-day cache — for when a slug override/fix ships after a game was
    already (wrongly) marked checked, or TSA/TA's page has visibly changed.
    """
    await conn.execute(
        "UPDATE platform_games SET guide_links_fetched_at = NULL, guide_url = NULL WHERE id = %s",
        (platform_game_id,),
    )
    await conn.execute(
        "UPDATE achievements SET guide_url = NULL WHERE platform_game_id = %s",
        (platform_game_id,),
    )


async def set_platform_game_guide_url(conn, platform_game_id: int, url: str) -> None:
    """
    Only call this once the scraper has confirmed the URL actually resolves
    to real achievement links — an unconfirmed slug guess is wrong often
    enough (edition/subtitle abbreviations) that it isn't safe to hand to
    the frontend as a fallback link.
    """
    await conn.execute(
        "UPDATE platform_games SET guide_url = %s WHERE id = %s", (url, platform_game_id),
    )


async def get_earned_counts(conn, linked_account_id: int) -> dict[str, dict]:
    """Return {platform_app_id: {earned, stored}} only for games that have achievement records stored."""
    rows = await _fetch(
        conn,
        """
        SELECT pg.platform_app_id, ug.earned_achievements,
               COUNT(a.id) AS stored_achievements
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN achievements a ON a.platform_game_id = pg.id
        WHERE ug.linked_account_id = %s
        GROUP BY pg.platform_app_id, ug.earned_achievements
        """,
        linked_account_id,
    )
    return {r["platform_app_id"]: {"earned": r["earned_achievements"], "stored": r["stored_achievements"]} for r in rows}


async def get_psn_games_missing_trophy_details(conn) -> set[str]:
    """
    npCommunicationIds of PSN games with trophies stored under a "Trophy <id>"
    placeholder name. The PSN sync used to read trophies only from the
    per-user endpoint, which carries earned status but no name, description
    or icon, so every trophy it stored looked like this — and its "nothing
    new earned" shortcut would otherwise leave them that way for good.
    """
    rows = await _fetch(
        conn,
        """
        SELECT DISTINCT pg.platform_app_id
        FROM platform_games pg
        JOIN achievements a ON a.platform_game_id = pg.id
        WHERE pg.platform = 'psn' AND a.name = 'Trophy ' || a.platform_ach_id
        """,
    )
    return {r["platform_app_id"] for r in rows}


async def upsert_igdb_game(conn, igdb_id: int, name: str, cover_url: str) -> None:
    await conn.execute(
        """
        INSERT INTO igdb_games (id, name, cover_url)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, cover_url = EXCLUDED.cover_url
        """,
        (igdb_id, name, cover_url),
    )


async def set_igdb_id(conn, platform_game_id: int, igdb_id: int) -> None:
    await conn.execute(
        "UPDATE platform_games SET igdb_id = %s WHERE id = %s",
        (igdb_id, platform_game_id),
    )


# --- Canonical games (same game on several platforms) -----------------------
# Grouping is only ever a user action: sync and enrichment never touch
# canonical_game_id. A `games` row is global (shared by every user who owns
# the linked platform entries); callers check ownership against the caller's
# library first.

async def owned_platform_game_ids(conn, user_id: int, ids: list[int]) -> set[int]:
    """The subset of `ids` that is in `user_id`'s library."""
    rows = await _fetch(
        conn,
        """
        SELECT DISTINCT pg.id
        FROM platform_games pg
        JOIN user_games ug ON ug.platform_game_id = pg.id
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        WHERE la.user_id = %s AND pg.id = ANY(%s)
        """,
        user_id, ids,
    )
    return {r["id"] for r in rows}


async def delete_orphan_games(conn) -> None:
    """Drop canonical games with fewer than two platform entries left."""
    await conn.execute(
        """
        DELETE FROM games g
        WHERE (SELECT COUNT(*) FROM platform_games pg WHERE pg.canonical_game_id = g.id) < 2
        """
    )


async def group_games(conn, user_id: int, ids: list[int]) -> int:
    """Link every platform game in `ids` to one canonical game.

    `ids` must already be validated (owned by user_id, >= 2 distinct). An
    existing group among them is reused (the lowest id), merging the rest
    into it; otherwise a new canonical game is created, named after the
    representative entry (highest completion, then most playtime).
    """
    existing = await _fetch(
        conn,
        """
        SELECT DISTINCT canonical_game_id
        FROM platform_games
        WHERE id = ANY(%s) AND canonical_game_id IS NOT NULL
        ORDER BY 1
        """,
        ids,
    )
    if existing:
        target = existing[0]["canonical_game_id"]
    else:
        rows = await _fetch(
            conn,
            """
            SELECT pg.id, pg.name, pg.igdb_id, ug.completion_pct, ug.playtime_minutes
            FROM platform_games pg
            JOIN user_games ug ON ug.platform_game_id = pg.id
            JOIN linked_accounts la ON la.id = ug.linked_account_id
            WHERE la.user_id = %s AND pg.id = ANY(%s)
            ORDER BY ug.completion_pct DESC, ug.playtime_minutes DESC NULLS LAST, pg.id
            """,
            user_id, ids,
        )
        igdb_ids = [r["igdb_id"] for r in rows if r["igdb_id"] and r["igdb_id"] > 0]
        target = await _fetchrow(
            conn,
            "INSERT INTO games (name, igdb_id) VALUES (%s, %s) RETURNING id",
            rows[0]["name"], min(igdb_ids) if igdb_ids else None,
        )
        target = target["id"]
    if len(existing) > 1:
        # The other groups are being absorbed: move what is left of them too.
        await conn.execute(
            "UPDATE platform_games SET canonical_game_id = %s WHERE canonical_game_id = ANY(%s)",
            (target, [e["canonical_game_id"] for e in existing[1:]]),
        )
    await conn.execute(
        "UPDATE platform_games SET canonical_game_id = %s WHERE id = ANY(%s)",
        (target, ids),
    )
    await delete_orphan_games(conn)
    return target


async def ungroup_games(conn, ids: list[int]) -> None:
    """Detach every platform game in `ids` from its canonical game."""
    await conn.execute(
        "UPDATE platform_games SET canonical_game_id = NULL WHERE id = ANY(%s)",
        (ids,),
    )
    await delete_orphan_games(conn)


async def set_igdb_aliases(conn, igdb_id: int, names: list[str]) -> None:
    """Replace the cached IGDB alternative names of one game and stamp it fetched."""
    await conn.execute("DELETE FROM igdb_game_aliases WHERE igdb_id = %s", (igdb_id,))
    if names:
        async with conn.cursor() as cur:
            await cur.executemany(
                "INSERT INTO igdb_game_aliases (igdb_id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                [(igdb_id, n) for n in names],
            )
    await conn.execute(
        "UPDATE igdb_games SET aliases_fetched_at = now() WHERE id = %s",
        (igdb_id,),
    )


async def set_sgdb_cover(conn, platform_game_id: int, cover_url: str) -> None:
    await conn.execute(
        "UPDATE platform_games SET sgdb_cover_url = %s WHERE id = %s",
        (cover_url, platform_game_id),
    )

# Per-game art override fields accepted by set_game_art / POST /api/art-set.
# cover maps onto the existing sgdb_cover_url column ('' is the historic reset
# marker); portrait/icon are the new override columns (NULL = automatic default,
# read via COALESCE in the game queries).
ART_FIELDS = ("cover", "portrait", "icon")
_ART_COLUMNS = {
    "cover": "sgdb_cover_url",
    "portrait": "portrait_cover_url",
    "icon": "icon_url_override",
}


async def set_game_art(conn, platform_game_id: int, field: str, url: str) -> int | None:
    """Set a per-game art URL override; url='' resets to the automatic default.
    Returns the game id, or None if platform_game_id does not exist."""
    column = _ART_COLUMNS[field]
    value = url if (field == "cover" or url) else None
    row = await _fetchrow(
        conn,
        f"UPDATE platform_games SET {column} = %s WHERE id = %s RETURNING id",
        value, platform_game_id,
    )
    return row["id"] if row else None


async def set_store_id(conn, platform_game_id: int, store_id: str) -> None:
    await conn.execute(
        "UPDATE platform_games SET store_id = %s WHERE id = %s",
        (store_id, platform_game_id),
    )


async def get_platform_game_by_key(conn, platform: str, platform_app_id: str) -> dict | None:
    return await _fetchrow(
        conn,
        "SELECT id, platform, platform_app_id, name, icon_url, total_achievements, gog_client_id "
        "FROM platform_games WHERE platform = %s AND platform_app_id = %s",
        platform, platform_app_id,
    )


async def set_gog_client_id(conn, platform_game_id: int, client_id: str) -> None:
    """Cache the per-game GOG client id so gogdb.org is only queried on first sight."""
    await conn.execute(
        "UPDATE platform_games SET gog_client_id = %s WHERE id = %s",
        (client_id, platform_game_id),
    )


async def set_account_credentials(conn, account_id: int, credentials: dict) -> None:
    """Replace the stored credentials JSONB (e.g. a rotated OAuth refresh token)."""
    await conn.execute(
        "UPDATE linked_accounts SET credentials = %s WHERE id = %s",
        (Jsonb(credentials), account_id),
    )


async def update_hltb(conn, platform_game_id: int, main: float | None, extra: float | None, complete: float | None) -> None:
    await conn.execute(
        "UPDATE platform_games SET hltb_main=%s, hltb_extra=%s, hltb_complete=%s WHERE id=%s",
        (main, extra, complete, platform_game_id),
    )


async def remove_user_game(conn, linked_account_id: int, platform: str, platform_app_id: str) -> None:
    await conn.execute(
        """
        DELETE FROM user_games ug
        USING platform_games pg
        WHERE ug.platform_game_id = pg.id
          AND ug.linked_account_id = %s
          AND pg.platform = %s
          AND pg.platform_app_id = %s
        """,
        (linked_account_id, platform, platform_app_id),
    )


async def repair_legacy_gog_exophase_rows(conn, linked_account_id: int) -> None:
    """
    Idempotent cleanup for GOG rows synced through Exophase before the direct
    GOG API sync existed: those platform_games are keyed by the Exophase slug
    ("dredge-gog") while the direct sync keys by numeric product id, so without
    this the library would show every game twice. Drops this account's
    non-numeric user_games rows, then any gog platform_games rows no user_games
    still reference (their achievements cascade with the game row).
    """
    await conn.execute(
        """
        DELETE FROM user_games ug
        USING platform_games pg
        WHERE ug.platform_game_id = pg.id
          AND ug.linked_account_id = %s
          AND pg.platform = 'gog'
          AND pg.platform_app_id !~ '^[0-9]+$'
        """,
        (linked_account_id,),
    )
    await conn.execute(
        """
        DELETE FROM platform_games pg
        WHERE pg.platform = 'gog'
          AND pg.platform_app_id !~ '^[0-9]+$'
          AND NOT EXISTS (SELECT 1 FROM user_games ug WHERE ug.platform_game_id = pg.id)
        """
    )


async def unlocks_since(conn, linked_account_id: int, since) -> list[dict]:
    """
    Achievements for this account whose platform-reported unlock time is
    after `since`. Used right after a sync to detect genuinely new unlocks —
    callers should pass the account's *previous* last_synced_at (and skip the
    call entirely if that's None, i.e. this is the account's first-ever
    sync, to avoid treating a whole synced-in backlog as "new").
    """
    return await _fetch(
        conn,
        """
        SELECT a.name AS achievement_name, a.icon_url, a.points,
               pg.name AS game_name, pg.platform, pg.id AS platform_game_id,
               ua.unlocked_at
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE ua.linked_account_id = %s AND ua.unlocked = TRUE AND ua.unlocked_at > %s
        ORDER BY ua.unlocked_at ASC
        """,
        linked_account_id, since,
    )


async def upsert_user_achievement(conn, linked_account_id: int, achievement_id: int,
                                   unlocked: bool, unlocked_at=None) -> None:
    await conn.execute(
        """
        INSERT INTO user_achievements (linked_account_id, achievement_id, unlocked, unlocked_at)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (linked_account_id, achievement_id) DO UPDATE
            SET unlocked    = EXCLUDED.unlocked,
                unlocked_at = EXCLUDED.unlocked_at
        """,
        (linked_account_id, achievement_id, unlocked, unlocked_at),
    )


async def cleanup_legacy_xbox_achievement_data(conn) -> dict[str, int]:
    """
    One-time (but idempotent — safe to run every boot) repair for three bugs
    found while chasing a "360 achievements not syncing" report, none of
    them in code still running today:

    1. Some now-gone version of the 360 sync stamped achievements with a
       value at or near 1753-01-01T00:00:00 — SQL Server's DATETIME
       minimum, a classic "no real date" placeholder — instead of either
       the real unlock time or no time at all. Today's 360 sync only ever
       creates a row for an achievement Xbox's live API confirms as
       earned in the first place (the legacy v1 API has no "list every
       achievement, locked or not" call), so a numeric-id achievement row
       existing at all is itself evidence the unlock was real; the
       corruption is confined to the *date*, not the completion status.
       An earlier version of this cleanup wrongly treated the whole row as
       fabricated and reset it to locked — that was backwards, and erased
       real progress. This only ever clears the placeholder date now,
       leaving `unlocked` untouched. That value was written by code that
       built a naive (timezone-less) datetime — psycopg/Postgres attaches
       whatever the writing session's timezone happened to be rather than
       assuming UTC, so the exact stored instant can drift by several hours
       from one deployment or historical run to another; matching only the
       one literal UTC instant silently missed rows written under a
       different session timezone. Matched here by a wide "obviously
       centuries before any Xbox existed" threshold instead of an exact
       equality, so drift like that can't hide a corrupted row. Today's
       sync never revisits achievements outside the earned set for 360
       titles, so it never got the chance to correct these — they would
       have sat there forever.

    2. Xbox's public API has no "list every achievement, locked or not" call
       for legacy titles, so a separate Exophase-backed importer
       (POST /api/exophase-import-icons) exists to backfill the full
       catalog + icons. Until just now it attached the rows it created to
       "the first xbox linked_account, whichever that is" rather than the
       account that actually owns the game — silently correct only for a
       single-Xbox-account household. In a multi-account one, this
       backfilled catalog was invisible to the account it was meant for.

    3. Because of (1), a game could carry the *same* achievement twice: once
       under Xbox's own numeric id (the one live syncs actually keep
       correct, but historically with no icon — Xbox's legacy API doesn't
       provide one) and once under a synthetic "exo-<slug>" id from (2)
       (has an icon, but nothing ever writes real unlock status to it).
       Merged here rather than just picking one, so the surviving row is
       both correctly kept up to date *and* has an icon.

    Returns counts for each step, for the caller to log.
    """
    fake_unlocks = await conn.execute(
        """
        UPDATE user_achievements ua
        SET unlocked_at = NULL
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE ua.achievement_id = a.id
          AND pg.platform = 'xbox'
          AND ua.unlocked_at < '1900-01-01T00:00:00+00:00'::timestamptz
        """,
    )

    # Merge: keep the numeric/native row (only kind a live sync ever
    # revisits), take the exo- row's icon if the numeric one doesn't have
    # one yet, then drop the exo- row. DISTINCT ON keeps this 1:1 even in
    # the unlikely case two numeric achievements normalize to the same name.
    await conn.execute(
        """
        WITH pairs AS (
            SELECT DISTINCT ON (exo.id)
                num.id AS keep_id, exo.id AS drop_id, exo.icon_url AS drop_icon
            FROM achievements exo
            JOIN achievements num
                ON num.platform_game_id = exo.platform_game_id
               AND regexp_replace(lower(num.name), '[^a-z0-9]+', '', 'g')
                 = regexp_replace(lower(exo.name), '[^a-z0-9]+', '', 'g')
               AND num.platform_ach_id !~ '^exo-'
            JOIN platform_games pg ON pg.id = exo.platform_game_id
            WHERE pg.platform = 'xbox' AND exo.platform_ach_id LIKE 'exo-%%'
            ORDER BY exo.id, num.id
        )
        UPDATE achievements SET icon_url = pairs.drop_icon
        FROM pairs
        WHERE achievements.id = pairs.keep_id
          AND achievements.icon_url IS NULL
          AND pairs.drop_icon IS NOT NULL
        """,
    )
    merged = await conn.execute(
        """
        WITH pairs AS (
            SELECT DISTINCT ON (exo.id) exo.id AS drop_id
            FROM achievements exo
            JOIN achievements num
                ON num.platform_game_id = exo.platform_game_id
               AND regexp_replace(lower(num.name), '[^a-z0-9]+', '', 'g')
                 = regexp_replace(lower(exo.name), '[^a-z0-9]+', '', 'g')
               AND num.platform_ach_id !~ '^exo-'
            JOIN platform_games pg ON pg.id = exo.platform_game_id
            WHERE pg.platform = 'xbox' AND exo.platform_ach_id LIKE 'exo-%%'
            ORDER BY exo.id, num.id
        )
        DELETE FROM achievements WHERE id IN (SELECT drop_id FROM pairs)
        """,
    )

    # Any exo- row still attached to an account that never actually owned
    # the game (bug 2, before today's fix). These only ever carry
    # unlocked=NULL placeholders — nothing real is lost by dropping them —
    # and re-running the icon import now attaches fresh ones correctly.
    reattach = await conn.execute(
        """
        DELETE FROM user_achievements ua
        USING achievements a, platform_games pg
        WHERE ua.achievement_id = a.id
          AND a.platform_game_id = pg.id
          AND pg.platform = 'xbox'
          AND a.platform_ach_id LIKE 'exo-%%'
          AND NOT EXISTS (
              SELECT 1 FROM user_games ug
              WHERE ug.linked_account_id = ua.linked_account_id
                AND ug.platform_game_id = pg.id
          )
        """,
    )

    return {
        "fake_dates_cleared": fake_unlocks.rowcount,
        "duplicate_achievements_merged": merged.rowcount,
        "misattributed_rows_removed": reattach.rowcount,
    }


async def repair_wrongly_locked_xbox_360_achievements(conn) -> int:
    """
    One-time (but idempotent) repair for a mistake in an earlier version of
    cleanup_legacy_xbox_achievement_data: it treated the 1753-dated rows as
    entirely fabricated and reset them to locked, when in fact only the
    *date* was corrupted — a numeric-id achievement row for a 360 title only
    ever gets created when Xbox's live API confirmed it as earned (the
    legacy API has no "list everything, locked or not" call), so the row
    existing at all is itself evidence the unlock was real.

    Undoing that blindly is unsafe: a locked, date-less, numeric-id
    achievement is completely normal for a *modern* Xbox title (contract v2
    returns the full catalog, locked included), so "numeric id + locked +
    no date" alone can't tell a wrongly-reset 360 achievement apart from a
    real "never played it" one. Only act where platform_games.is_360 is
    confirmed true by a live sync — for those titles specifically, a locked
    numeric-id row could only ever have come from this mistake.

    Call this after a sync has had a chance to populate is_360 (it's NULL
    until then), not at boot before any sync has run — a title not yet
    resynced under the new code is simply left alone until it is.

    Returns the number of achievements restored, for the caller to log.
    """
    restored = await conn.execute(
        """
        UPDATE user_achievements ua
        SET unlocked = TRUE
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE ua.achievement_id = a.id
          AND pg.platform = 'xbox'
          AND pg.is_360 = TRUE
          AND a.platform_ach_id !~ '^exo-'
          AND ua.unlocked = FALSE
          AND ua.unlocked_at IS NULL
        """,
    )
    return restored.rowcount


async def get_profile(conn) -> dict:
    row = await _fetchrow(conn, "SELECT display_name, avatar_url FROM profile WHERE id = 1")
    return dict(row) if row else {"display_name": None, "avatar_url": None}


async def update_profile(conn, display_name: str | None, avatar_url: str | None) -> dict:
    """Overwrites both fields (not a partial patch) — pass None to clear a field
    back to its default, since the caller always submits the whole form."""
    row = await _fetchrow(
        conn,
        """
        UPDATE profile SET display_name = %s, avatar_url = %s
        WHERE id = 1
        RETURNING display_name, avatar_url
        """,
        display_name, avatar_url,
    )
    return dict(row)


# ── Library: the games list, one game, and grouping ────────────────────────

# Estimated hours still needed to reach 100% on a game: its How Long To Beat
# completionist figure scaled by the fraction of achievements still unearned.
# NULL whenever there's no usable figure — never looked up, or HLTB had none
# (the enrichment stores -1 in hltb_main for that case and leaves the rest
# NULL) — so callers can sort those last rather than treating "unknown" as
# "instant". Both columns are NUMERIC, so ROUND(value, 1) needs no cast.
_HLTB_REMAINING_SQL = """
        CASE WHEN pg.hltb_complete > 0
             THEN ROUND(pg.hltb_complete * (100 - ug.completion_pct) / 100, 1)
        END
"""


# Platform entries of the same canonical game are shown as one deck. Every
# row is bucketed by `gkey` (its canonical game, or -id for an entry on its
# own); the g_* window values aggregate the whole bucket so a deck's totals
# never depend on the active filters, and `rn = 1` picks the representative
# entry (highest completion, then most playtime). For ungrouped entries each
# g_* value is simply the entry's own.
_DECK_KEY = "COALESCE(pg.canonical_game_id, -pg.id)"

_BASE_CTE = f"""
    WITH base AS (
        SELECT
            pg.id               AS platform_game_id,
            pg.platform,
            pg.platform_app_id,
            CASE WHEN pg.platform = 'ubisoft' THEN COALESCE(ig.name, pg.name) ELSE pg.name END AS name,
            COALESCE(pg.icon_url_override, pg.icon_url) AS icon_url,
            pg.store_id,
            pg.psn_console,
            pg.sgdb_cover_url,
            COALESCE(pg.portrait_cover_url, ig.cover_url) AS igdb_cover_url,
            ug.playtime_minutes,
            ug.earned_achievements,
            ug.total_achievements,
            ug.completion_pct,
            ug.last_played_at,
            {_HLTB_REMAINING_SQL} AS hltb_remaining,
            pg.canonical_game_id,
            g.name               AS canonical_name,
            pg.name              AS raw_name,
            {_DECK_KEY}          AS gkey,
            MAX(ug.completion_pct) OVER w AS g_pct,
            MAX(ug.earned_achievements) OVER w AS g_earned,
            SUM(COALESCE(ug.playtime_minutes, 0)) OVER w AS g_play,
            MAX(ug.last_played_at) OVER w AS g_last,
            MIN(({_HLTB_REMAINING_SQL})) OVER w AS g_hltb,
            ROW_NUMBER() OVER (PARTITION BY {_DECK_KEY}
                ORDER BY ug.completion_pct DESC, ug.playtime_minutes DESC NULLS LAST, pg.id) AS rn
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        LEFT JOIN games g ON g.id = pg.canonical_game_id
        LEFT JOIN igdb_games ig ON ig.id = pg.igdb_id AND pg.igdb_id > 0
        WHERE ug.total_achievements > 0 AND la.user_id = %s
        WINDOW w AS (PARTITION BY {_DECK_KEY})
    )
"""

# Deck-level completion: completed = some entry at 100%, in progress =
# something earned but no entry at 100%, not started = nothing earned anywhere.
_DECK_COMPLETION_FILTERS = {
    "completed": "g_pct >= 100",
    "in_progress": "g_earned > 0 AND g_pct < 100",
    "not_started": "g_earned = 0",
}

_DECK_ORDER = {
    "completion": "g_pct DESC, gkey",
    "recent": "g_last DESC NULLS LAST, gkey",
    "playtime": "g_play DESC, gkey",
    "name": "COALESCE(canonical_name, name) ASC, gkey",
    # Already-mastered decks sort last however little time they'd "need":
    # there's no remaining time to spend on a game that's already at 100%,
    # so they'd otherwise pin themselves to the top of a list whose whole
    # purpose is picking what to finish next.
    "fastest": "CASE WHEN g_pct >= 100 THEN 1 ELSE 0 END, g_hltb ASC NULLS LAST, gkey",
}


async def get_deck_members(conn, user_id: int, gkeys: list[int]) -> list[dict]:
    """Every member of the user's groups, whatever the active filters are."""
    return await _fetch(
        conn,
        _BASE_CTE
        + """
        SELECT * FROM base
        WHERE canonical_game_id = ANY(%s)
        ORDER BY gkey, completion_pct DESC, playtime_minutes DESC NULLS LAST, platform_game_id
        """,
        user_id, gkeys,
    )


async def get_deck_progress_rows(conn, user_id: int, gkeys: list[int]) -> list[dict]:
    """One row per achievement of the given groups, with its unlock state."""
    return await _fetch(
        conn,
        """
        SELECT pg.canonical_game_id AS gkey, pg.id AS platform_game_id,
               a.id AS achievement_id, a.name,
               COALESCE(ua.unlocked, FALSE) AS unlocked
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        JOIN achievements a ON a.platform_game_id = pg.id
        LEFT JOIN user_achievements ua
               ON ua.achievement_id = a.id AND ua.linked_account_id = ug.linked_account_id
        WHERE la.user_id = %s AND ug.total_achievements > 0
          AND pg.canonical_game_id = ANY(%s)
        """,
        user_id, gkeys,
    )


async def get_games_page(
    conn, user_id: int, *, sort: str, platform: str | None, console: str | None,
    search: str | None, completion: str | None, page: int, page_size: int,
) -> tuple[int, list[dict]]:
    """One page of library rows and the deck count behind it.

    One row per deck (or per ungrouped entry). Orderings end with the deck
    key — monotonic in pg.id for ungrouped entries — so paginated results
    stay stable however many rows share a sort value.
    """
    offset = (page - 1) * page_size
    # Filters pick the decks to show: a deck matches when any member does.
    filters: list[str] = []
    params: list = [user_id]
    if platform:
        filters.append("platform = %s")
        params.append(platform)
    if console:
        # Token match: a game tagged "PS5,PS4" appears under the PS5 filter too.
        filters.append("strpos(',' || psn_console || ',', %s) > 0")
        params.append(f",{console},")
    if search:
        # raw_name is the synced platform name; a deck also matches its canonical name.
        filters.append("(raw_name ILIKE %s OR canonical_name ILIKE %s)")
        params += [f"%{search}%"] * 2
    if completion:
        filters.append(f"({_DECK_COMPLETION_FILTERS[completion]})")
    hit = "SELECT DISTINCT gkey FROM base"
    if filters:
        hit += " WHERE " + " AND ".join(filters)

    total_row = await _fetchrow(
        conn,
        _BASE_CTE + f"SELECT COUNT(*) AS cnt FROM ({hit}) AS hit",
        *params,
    )
    rows = await _fetch(
        conn,
        _BASE_CTE
        + f"""
        SELECT base.* FROM base
        JOIN ({hit}) AS hit USING (gkey)
        WHERE rn = 1
        ORDER BY {_DECK_ORDER[sort]}
        LIMIT %s OFFSET %s
        """,
        *params, page_size, offset,
    )
    return total_row["cnt"], rows


async def get_psn_consoles(conn, user_id: int) -> list[dict]:
    """Distinct individual PSN console tokens (PS5/PS4/PSVITA/PS3) across the user's games."""
    return await _fetch(
        conn,
        """
        SELECT DISTINCT trim(t) AS console
        FROM platform_games pg
        JOIN user_games ug ON ug.platform_game_id = pg.id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        CROSS JOIN LATERAL unnest(string_to_array(pg.psn_console, ',')) AS t
        WHERE pg.platform = 'psn' AND pg.psn_console IS NOT NULL
        ORDER BY 1
        """,
        user_id,
    )


_RARITY_TIER_SQL = {
    "Legendary": "a.rarity_pct <= 1",
    "Epic": "a.rarity_pct > 1 AND a.rarity_pct <= 5",
    "Rare": "a.rarity_pct > 5 AND a.rarity_pct <= 20",
    "Uncommon": "a.rarity_pct > 20 AND a.rarity_pct <= 50",
    "Common": "a.rarity_pct > 50",
}


async def search_achievements(
    conn, user_id: int, *, q: str | None, rarity: str | None, platform: str | None,
    unlocked: str | None, sort: str, page: int, page_size: int,
) -> tuple[int, list[dict]]:
    """Achievements across the whole library, not just within one game."""
    order = {
        "rarity": "a.rarity_pct ASC NULLS LAST, a.id",
        "name": "a.name ASC, a.id",
        "points": "a.points DESC NULLS LAST, a.id",
        "unlocked_at": "ua.unlocked_at DESC NULLS LAST, a.id",
    }[sort]

    # Both the JOIN's "la.user_id = %s" and any filter placeholders below are
    # interpolated into the same query string, so this param must come first
    # to match its position in the SQL text (right after the games-I-own
    # join, before the WHERE filters).
    filters = []
    params: list = [user_id]

    if q:
        filters.append("(a.name ILIKE %s OR a.description ILIKE %s)")
        params.extend([f"%{q}%", f"%{q}%"])
    if platform:
        filters.append("pg.platform = %s")
        params.append(platform)
    if unlocked == "true":
        filters.append("ua.unlocked = TRUE")
    elif unlocked == "false":
        filters.append("(ua.unlocked IS NULL OR ua.unlocked = FALSE)")
    if rarity:
        filters.append(_RARITY_TIER_SQL[rarity])

    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    offset = (page - 1) * page_size

    total_row = await _fetchrow(
        conn,
        f"""
        SELECT COUNT(*) AS cnt
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        JOIN user_games ug ON ug.platform_game_id = pg.id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        LEFT JOIN user_achievements ua ON ua.achievement_id = a.id AND ua.linked_account_id = la.id
        {where}
        """,
        *params,
    )
    rows = await _fetch(
        conn,
        f"""
        SELECT
            a.platform_ach_id, a.name, a.description, a.icon_url, a.points, a.rarity_pct,
            ua.unlocked, ua.unlocked_at,
            pg.id AS platform_game_id, pg.name AS game_name, pg.platform,
            pg.sgdb_cover_url, COALESCE(pg.icon_url_override, pg.icon_url) AS game_icon_url
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        JOIN user_games ug ON ug.platform_game_id = pg.id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        LEFT JOIN user_achievements ua ON ua.achievement_id = a.id AND ua.linked_account_id = la.id
        {where}
        ORDER BY {order}
        LIMIT %s OFFSET %s
        """,
        *params, page_size, offset,
    )
    return total_row["cnt"], rows


async def get_grouping_suggestion_rows(conn, user_id: int) -> list[dict]:
    """The user's platform entries, with what grouping needs to compare them."""
    return await _fetch(
        conn,
        """
        SELECT pg.id AS platform_game_id, pg.platform, pg.psn_console, pg.name,
               MAX(ug.completion_pct) AS completion_pct, pg.canonical_game_id,
               CASE WHEN pg.igdb_id > 0 THEN pg.igdb_id END AS igdb_id,
               (SELECT ig2.name FROM igdb_games ig2 WHERE ig2.id = pg.igdb_id) AS igdb_name,
               COALESCE((
                   SELECT array_agg(a.name) FROM igdb_game_aliases a WHERE a.igdb_id = pg.igdb_id
               ), '{}') AS aliases
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id
        WHERE la.user_id = %s AND ug.total_achievements > 0
        GROUP BY pg.id
        """,
        user_id,
    )


async def list_dismissed_group_pairs(conn, user_id: int) -> list[dict]:
    """Game pairs this user has already said are not the same game."""
    return await _fetch(
        conn,
        "SELECT pg_a, pg_b FROM game_group_dismissed WHERE user_id = %s",
        user_id,
    )


async def dismiss_group_pairs(conn, user_id: int, pairs: list[tuple[int, int]]) -> None:
    """Remember pairs of entries that are not the same game, for this user."""
    async with conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO game_group_dismissed (user_id, pg_a, pg_b)
            VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
            """,
            [(user_id, a, b) for a, b in pairs],
        )


async def get_game_detail(conn, user_id: int, platform_game_id: int) -> dict | None:
    """One game's row as the user sees it: their own progress, plus the catalog art."""
    return await _fetchrow(
        conn,
        """
        SELECT
            pg.id               AS platform_game_id,
            pg.platform,
            pg.platform_app_id,
            CASE WHEN pg.platform = 'ubisoft' THEN COALESCE(ig.name, pg.name) ELSE pg.name END AS name,
            COALESCE(pg.icon_url_override, pg.icon_url) AS icon_url,
            pg.store_id,
            pg.psn_console,
            pg.sgdb_cover_url,
            pg.guide_url,
            pg.hltb_main,
            pg.hltb_extra,
            pg.hltb_complete,
            pg.portrait_cover_url,
            COALESCE(pg.portrait_cover_url, ig.cover_url) AS igdb_cover_url,
            ug.linked_account_id,
            ug.playtime_minutes,
            ug.earned_achievements,
            ug.total_achievements,
            ug.completion_pct,
            ug.last_played_at
        FROM user_games ug
        JOIN platform_games pg ON pg.id = ug.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        LEFT JOIN igdb_games ig ON ig.id = pg.igdb_id AND pg.igdb_id > 0
        WHERE pg.id = %s
        """,
        user_id, platform_game_id,
    )


async def get_game_rarity_summary(conn, platform_game_id: int, linked_account_id: int) -> list[dict]:
    """Unlocked-achievement counts per rarity tier, rarest tier first."""
    return await _fetch(
        conn,
        """
        SELECT tier, COUNT(*) AS cnt FROM (
            SELECT CASE
                WHEN a.rarity_pct <= 1  THEN 'Legendary'
                WHEN a.rarity_pct <= 5  THEN 'Epic'
                WHEN a.rarity_pct <= 20 THEN 'Rare'
                WHEN a.rarity_pct <= 50 THEN 'Uncommon'
                ELSE 'Common'
            END AS tier
            FROM user_achievements ua
            JOIN achievements a ON a.id = ua.achievement_id
            WHERE a.platform_game_id = %s AND ua.linked_account_id = %s
              AND ua.unlocked = true AND a.rarity_pct IS NOT NULL
        ) sub GROUP BY tier ORDER BY MIN(
            CASE tier
                WHEN 'Legendary' THEN 1 WHEN 'Epic' THEN 2
                WHEN 'Rare' THEN 3 WHEN 'Uncommon' THEN 4 ELSE 5
            END
        )
        """,
        platform_game_id, linked_account_id,
    )


async def get_game_points_total(conn, platform_game_id: int, linked_account_id: int) -> int:
    """Points from the achievements this account has unlocked in one game."""
    row = await _fetchrow(
        conn,
        """
        SELECT SUM(a.points) AS total_points
        FROM user_achievements ua
        JOIN achievements a ON a.id = ua.achievement_id
        WHERE a.platform_game_id = %s AND ua.linked_account_id = %s
          AND ua.unlocked = true AND a.points IS NOT NULL
        """,
        platform_game_id, linked_account_id,
    )
    return int(row["total_points"] or 0) if row else 0


async def platform_game_exists(conn, platform_game_id: int) -> bool:
    return await _fetchrow(
        conn, "SELECT id FROM platform_games WHERE id = %s", platform_game_id,
    ) is not None


async def get_platform_game_guide_url(conn, platform_game_id: int) -> str | None:
    row = await _fetchrow(conn, "SELECT guide_url FROM platform_games WHERE id = %s", platform_game_id)
    return row["guide_url"] if row else None


async def list_game_achievements(conn, user_id: int, platform_game_id: int) -> list[dict]:
    """One game's achievements as the user sees them: unlocked first, then by name."""
    return await _fetch(
        conn,
        """
        SELECT
            a.platform_ach_id,
            a.name,
            a.description,
            a.icon_url,
            a.points,
            a.rarity_pct,
            a.guide_url,
            ua.unlocked,
            ua.unlocked_at
        FROM achievements a
        JOIN user_games ug ON ug.platform_game_id = a.platform_game_id
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        LEFT JOIN user_achievements ua ON ua.achievement_id = a.id AND ua.linked_account_id = la.id
        WHERE a.platform_game_id = %s
        ORDER BY ua.unlocked DESC NULLS LAST, a.name
        """,
        user_id, platform_game_id,
    )


async def get_xbox_platform_game(conn, platform_game_id: int) -> dict | None:
    """The row's name, only when that id belongs to an Xbox game."""
    return await _fetchrow(
        conn,
        "SELECT name FROM platform_games WHERE id = %s AND platform = 'xbox'",
        platform_game_id,
    )


async def list_raw_achievement_names(conn, platform_game_id: int) -> list[dict]:
    """Every stored achievement name for a game, NULLs included."""
    return await _fetch(
        conn,
        "SELECT name FROM achievements WHERE platform_game_id = %s",
        platform_game_id,
    )


async def list_xbox_owner_ids(conn, platform_game_id: int) -> list[int]:
    """linked_account ids of the Xbox accounts that actually own this game."""
    rows = await _fetch(
        conn,
        "SELECT DISTINCT ug.linked_account_id FROM user_games ug "
        "JOIN linked_accounts la ON la.id = ug.linked_account_id "
        "WHERE ug.platform_game_id = %s AND la.platform = 'xbox'",
        platform_game_id,
    )
    return [r["linked_account_id"] for r in rows]


# ── Statistics, milestones, chase list and activity ────────────────────────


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


# ── Admin tools, ops and diagnostics ────────────────────────────────────────


async def get_first_admin_id(conn) -> int | None:
    """Id of the oldest admin account, or None on a brand-new install.

    The lifespan env-seed migration attaches server-level .env credentials to
    this account (see config.env_seed_accounts), and skips seeding entirely
    while no admin exists yet.
    """
    row = await _fetchrow(conn, "SELECT id FROM users WHERE is_admin ORDER BY id LIMIT 1")
    return row["id"] if row else None


async def clear_exophase_icons(conn) -> None:
    """Drop every Exophase-sourced icon so the enrichment pass refetches them."""
    await conn.execute(
        "UPDATE achievements SET icon_url = NULL "
        "WHERE icon_url LIKE '%exophase%'"
    )


async def list_achievements_of_xbox_game_name(conn, game_name: str) -> list[dict]:
    """id + name of the achievements of the Xbox games stored under this name."""
    return await _fetch(
        conn,
        """
        SELECT a.id, a.name FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE pg.platform = 'xbox' AND pg.name = %s
        """,
        game_name,
    )


async def list_xbox_platform_games(conn) -> list[dict]:
    """id + name of every Xbox game, for slug/prefix matching by hand."""
    return await _fetch(conn, "SELECT id, name FROM platform_games WHERE platform = 'xbox'")


async def list_game_achievement_ids(conn, platform_game_id: int) -> list[dict]:
    """id + name of one game's achievements (by id, not by game name)."""
    return await _fetch(
        conn,
        "SELECT a.id, a.name FROM achievements a WHERE a.platform_game_id = %s",
        platform_game_id,
    )


async def get_xbox_game_id_by_name(conn, name: str) -> dict | None:
    """The id of the Xbox game stored under exactly this name, if any."""
    return await _fetchrow(
        conn,
        "SELECT id FROM platform_games WHERE platform = 'xbox' AND name = %s",
        name,
    )


async def set_achievement_icon(conn, achievement_id: int, icon_url: str) -> None:
    """Point one achievement at an icon URL."""
    await conn.execute(
        "UPDATE achievements SET icon_url = %s WHERE id = %s",
        (icon_url, achievement_id),
    )


async def clear_hltb(conn) -> None:
    """Wipe every HLTB playtime so the enrichment pass refills them."""
    await conn.execute("UPDATE platform_games SET hltb_main=NULL, hltb_extra=NULL, hltb_complete=NULL")


async def reset_failed_igdb_ids(conn, platform: str) -> None:
    """Turn this platform's failed (-1) IGDB lookups back into 'not tried yet'."""
    await conn.execute(
        "UPDATE platform_games SET igdb_id = NULL WHERE platform = %s AND igdb_id = -1",
        (platform,),
    )


async def list_xbox_accounts_by_game_count(conn, user_id: int) -> list[dict]:
    """This user's Xbox accounts, biggest stored library first (dedupe keeps it)."""
    return await _fetch(
        conn,
        """
        SELECT la.id, la.external_id, COUNT(ug.id) AS games
        FROM linked_accounts la
        LEFT JOIN user_games ug ON ug.linked_account_id = la.id
        WHERE la.platform = 'xbox' AND la.user_id = %s
        GROUP BY la.id, la.external_id
        ORDER BY games DESC
        """,
        user_id,
    )


async def list_duplicate_xbox_game_groups(conn) -> list[dict]:
    """Sets of Xbox games sharing a lowercased name: ids and names per set."""
    return await _fetch(
        conn,
        """
        SELECT lower(pg.name) AS key, array_agg(pg.id) AS ids, array_agg(pg.name) AS names
        FROM platform_games pg
        WHERE pg.platform = 'xbox'
        GROUP BY lower(pg.name)
        HAVING COUNT(*) > 1
        """,
    )


async def list_duplicate_xbox_game_rows(conn, ids: list[int]) -> list[dict]:
    """Earned/total achievement counts for those games, best candidate first."""
    return await _fetch(
        conn,
        """
        SELECT pg.id, COALESCE(MAX(ug.earned_achievements), 0) AS earned,
               COALESCE(MAX(ug.total_achievements), 0) AS total
        FROM platform_games pg
        LEFT JOIN user_games ug ON ug.platform_game_id = pg.id
        WHERE pg.id = ANY(%s)
        GROUP BY pg.id
        ORDER BY earned DESC, total DESC
        """,
        ids,
    )


async def delete_platform_games(conn, ids: list[int]) -> None:
    """Delete these game rows (their achievements cascade)."""
    await conn.execute("DELETE FROM platform_games WHERE id = ANY(%s)", (ids,))


async def get_platform_game_title(conn, platform_game_id: int) -> dict | None:
    """The platform's own app/title id plus the stored name, for one game."""
    return await _fetchrow(
        conn,
        "SELECT platform_app_id, name FROM platform_games WHERE id = %s",
        platform_game_id,
    )


async def list_platform_game_owners(conn, platform_game_id: int) -> list[dict]:
    """The Xbox accounts that own a game, with the family member behind each."""
    return await _fetch(
        conn,
        "SELECT DISTINCT la.external_id AS xuid, la.display_name, u.username "
        "FROM user_games ug "
        "JOIN linked_accounts la ON la.id = ug.linked_account_id "
        "JOIN users u ON u.id = la.user_id "
        "WHERE ug.platform_game_id = %s AND la.platform = 'xbox'",
        platform_game_id,
    )


async def list_xbox_games_by_missing_icons(conn) -> list[dict]:
    """Xbox games ranked by how many achievements still have no icon."""
    return await _fetch(
        conn,
        """
        SELECT DISTINCT pg.name, COUNT(a.id) FILTER (WHERE a.icon_url IS NULL) AS missing_icons
        FROM platform_games pg
        JOIN achievements a ON a.platform_game_id = pg.id
        WHERE pg.platform = 'xbox'
        GROUP BY pg.name
        ORDER BY missing_icons DESC
        """,
    )
