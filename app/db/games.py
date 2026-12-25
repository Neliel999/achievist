"""The platform game catalog, libraries, IGDB refs and the games page queries."""

from app.db import fetch, fetchrow


async def upsert_platform_game(conn, platform: str, platform_app_id: str, name: str,
                                icon_url: str | None, total_achievements: int,
                                store_id: str | None = None,
                                xbox_pfn: str | None = None,
                                is_360: bool | None = None,
                                psn_console: str | None = None) -> int:
    row = await fetchrow(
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
async def get_platform_game_by_key(conn, platform: str, platform_app_id: str) -> dict | None:
    return await fetchrow(
        conn,
        "SELECT id, platform, platform_app_id, name, icon_url, total_achievements, gog_client_id "
        "FROM platform_games WHERE platform = %s AND platform_app_id = %s",
        platform, platform_app_id,
    )


async def get_platform_game_platform_name(conn, platform_game_id: int) -> dict | None:
    """platform + name of one platform game, by id."""
    return await fetchrow(
        conn,
        "SELECT platform, name FROM platform_games WHERE id = %s",
        platform_game_id,
    )
async def owned_platform_game_ids(conn, user_id: int, ids: list[int]) -> set[int]:
    """The subset of `ids` that is in `user_id`'s library."""
    rows = await fetch(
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


async def list_games_needing_igdb_lookup(conn, include_failed: bool = False) -> list[dict]:
    """Games with achievements whose IGDB cover lookup hasn't run yet —
    or, with include_failed, also the ones already marked failed (-1)."""
    if include_failed:
        return await fetch(
            conn,
            "SELECT id, name, platform FROM platform_games WHERE (igdb_id IS NULL OR igdb_id = -1) AND total_achievements > 0",
        )
    return await fetch(
        conn,
        "SELECT id, name, platform FROM platform_games WHERE igdb_id IS NULL AND total_achievements > 0",
    )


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


async def list_igdb_games_needing_aliases(conn) -> list[dict]:
    """IGDB games referenced by a matched platform game whose alternative
    names haven't been cached yet (feeds grouping suggestions)."""
    return await fetch(
        conn,
        """
        SELECT id FROM igdb_games
        WHERE aliases_fetched_at IS NULL
          AND id IN (SELECT igdb_id FROM platform_games WHERE igdb_id > 0)
        """,
    )


async def set_gog_client_id(conn, platform_game_id: int, client_id: str) -> None:
    """Cache the per-game GOG client id so gogdb.org is only queried on first sight."""
    await conn.execute(
        "UPDATE platform_games SET gog_client_id = %s WHERE id = %s",
        (client_id, platform_game_id),
    )


async def update_hltb(conn, platform_game_id: int, main: float | None, extra: float | None, complete: float | None) -> None:
    await conn.execute(
        "UPDATE platform_games SET hltb_main=%s, hltb_extra=%s, hltb_complete=%s WHERE id=%s",
        (main, extra, complete, platform_game_id),
    )


async def list_games_missing_hltb(conn) -> list[dict]:
    """Games with achievements whose HowLongToBeat lookup hasn't run yet."""
    return await fetch(
        conn,
        "SELECT id, name FROM platform_games WHERE hltb_main IS NULL AND total_achievements > 0",
    )
async def get_psn_games_missing_trophy_details(conn) -> set[str]:
    """
    npCommunicationIds of PSN games with trophies stored under a "Trophy <id>"
    placeholder name. The PSN sync used to read trophies only from the
    per-user endpoint, which carries earned status but no name, description
    or icon, so every trophy it stored looked like this — and its "nothing
    new earned" shortcut would otherwise leave them that way for good.
    """
    rows = await fetch(
        conn,
        """
        SELECT DISTINCT pg.platform_app_id
        FROM platform_games pg
        JOIN achievements a ON a.platform_game_id = pg.id
        WHERE pg.platform = 'psn' AND a.name = 'Trophy ' || a.platform_ach_id
        """,
    )
    return {r["platform_app_id"] for r in rows}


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


async def platform_game_exists(conn, platform_game_id: int) -> bool:
    return await fetchrow(
        conn, "SELECT id FROM platform_games WHERE id = %s", platform_game_id,
    ) is not None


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


async def get_xbox_platform_game(conn, platform_game_id: int) -> dict | None:
    """The row's name, only when that id belongs to an Xbox game."""
    return await fetchrow(
        conn,
        "SELECT name FROM platform_games WHERE id = %s AND platform = 'xbox'",
        platform_game_id,
    )


async def list_raw_achievement_names(conn, platform_game_id: int) -> list[dict]:
    """Every stored achievement name for a game, NULLs included."""
    return await fetch(
        conn,
        "SELECT name FROM achievements WHERE platform_game_id = %s",
        platform_game_id,
    )


async def list_xbox_owner_ids(conn, platform_game_id: int) -> list[int]:
    """linked_account ids of the Xbox accounts that actually own this game."""
    rows = await fetch(
        conn,
        "SELECT DISTINCT ug.linked_account_id FROM user_games ug "
        "JOIN linked_accounts la ON la.id = ug.linked_account_id "
        "WHERE ug.platform_game_id = %s AND la.platform = 'xbox'",
        platform_game_id,
    )
    return [r["linked_account_id"] for r in rows]
