"""Library and game-detail reads shaped for the games screens."""

from app.db import fetch, fetchrow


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
    return await fetch(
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
    return await fetch(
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

    total_row = await fetchrow(
        conn,
        _BASE_CTE + f"SELECT COUNT(*) AS cnt FROM ({hit}) AS hit",
        *params,
    )
    rows = await fetch(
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
    return await fetch(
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


async def get_game_detail(conn, user_id: int, platform_game_id: int) -> dict | None:
    """One game's row as the user sees it: their own progress, plus the catalog art."""
    return await fetchrow(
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
    return await fetch(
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
    row = await fetchrow(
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


async def list_game_achievements(conn, user_id: int, platform_game_id: int) -> list[dict]:
    """One game's achievements as the user sees them: unlocked first, then by name."""
    return await fetch(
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
