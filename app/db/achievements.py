"""Achievements, per-account unlocks, guide links and achievement search."""

from app.db import fetch, fetchrow


async def upsert_achievement(conn, platform_game_id: int, platform_ach_id: str,
                              name: str, description: str | None,
                              icon_url: str | None, points: int | None,
                              rarity_pct: float | None) -> int:
    row = await fetchrow(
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
async def unlocks_since(conn, linked_account_id: int, since) -> list[dict]:
    """
    Achievements for this account whose platform-reported unlock time is
    after `since`. Used right after a sync to detect genuinely new unlocks —
    callers should pass the account's *previous* last_synced_at (and skip the
    call entirely if that's None, i.e. this is the account's first-ever
    sync, to avoid treating a whole synced-in backlog as "new").
    """
    return await fetch(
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
_GUIDE_REFRESH_INTERVAL = "30 days"


async def guide_links_need_refresh(conn, platform_game_id: int) -> bool:
    row = await fetchrow(
        conn,
        "SELECT platform, guide_links_fetched_at FROM platform_games WHERE id = %s",
        platform_game_id,
    )
    if not row:
        return False
    # Lazy import: the platform modules import this module at module level,
    # so importing the registry here at top level would be circular.
    from app.platforms import PLATFORMS
    cls = PLATFORMS.get(row["platform"])
    if cls is None or cls.GUIDE_SITE is None:
        return False
    if row["guide_links_fetched_at"] is None:
        return True
    stale = await fetchrow(
        conn,
        f"SELECT (guide_links_fetched_at < now() - interval '{_GUIDE_REFRESH_INTERVAL}') AS stale "
        "FROM platform_games WHERE id = %s",
        platform_game_id,
    )
    return bool(stale and stale["stale"])


async def list_achievement_names(conn, platform_game_id: int) -> list[dict]:
    return await fetch(
        conn,
        "SELECT id, name FROM achievements WHERE platform_game_id = %s AND name IS NOT NULL",
        platform_game_id,
    )


async def list_unmatched_achievement_names(conn, platform_game_id: int, limit: int) -> list[dict]:
    """Achievements still missing a guide_url, oldest/lowest-id first, capped for quota-bounded lookups."""
    return await fetch(
        conn,
        "SELECT id, name FROM achievements "
        "WHERE platform_game_id = %s AND name IS NOT NULL AND guide_url IS NULL "
        "ORDER BY id LIMIT %s",
        platform_game_id, limit,
    )


async def has_unmatched_achievements(conn, platform_game_id: int) -> bool:
    row = await fetchrow(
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


async def get_platform_game_guide_url(conn, platform_game_id: int) -> str | None:
    row = await fetchrow(conn, "SELECT guide_url FROM platform_games WHERE id = %s", platform_game_id)
    return row["guide_url"] if row else None
async def get_earned_counts(conn, linked_account_id: int) -> dict[str, dict]:
    """Return {platform_app_id: {earned, stored}} only for games that have achievement records stored."""
    rows = await fetch(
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


async def set_achievement_icon(conn, achievement_id: int, icon_url: str) -> None:
    """Point one achievement at an icon URL."""
    await conn.execute(
        "UPDATE achievements SET icon_url = %s WHERE id = %s",
        (icon_url, achievement_id),
    )


async def list_xbox_achievements_missing_icons(conn) -> list[dict]:
    """Xbox achievements with no icon yet (earned and locked alike), joined to
    their game's name for the Exophase title matching."""
    return await fetch(
        conn,
        """
        SELECT a.id, a.name, pg.name AS game_name
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE pg.platform = 'xbox' AND a.icon_url IS NULL
        """,
    )


async def dedupe_stored_achievements(conn, platform_game_id: int) -> None:
    """
    Collapse achievement rows for a platform_game that represent the same
    achievement under slightly different text — leftover from before the
    scraper-side dedupe existed, so already-synced games would otherwise keep
    their stale duplicates forever (the incremental-sync cache skips
    re-scraping once counts already match, so fixed-forward dedupe logic
    never runs for them). Grouped by normalized name (case/punctuation
    stripped), matching the scraper's key — an exact-text match missed
    duplicates that differ in capitalization/punctuation (e.g. "DIY" vs
    "Diy", "Escape From..." vs "Escape from..."). Keeps whichever duplicate
    has an unlocked record (if any), else whichever has a description, else
    the lowest id; deletes the rest (user_achievements cascade-deletes with
    them).
    """
    await conn.execute(
        """
        WITH ranked AS (
            SELECT a.id,
                   ROW_NUMBER() OVER (
                       PARTITION BY a.platform_game_id, regexp_replace(lower(a.name), '[^a-z0-9]+', '', 'g')
                       ORDER BY
                           EXISTS (
                               SELECT 1 FROM user_achievements ua
                               WHERE ua.achievement_id = a.id AND ua.unlocked
                           ) DESC,
                           (a.description IS NOT NULL) DESC,
                           a.id ASC
                   ) AS rn
            FROM achievements a
            WHERE a.platform_game_id = %s
        )
        DELETE FROM achievements WHERE id IN (SELECT id FROM ranked WHERE rn > 1)
        """,
        (platform_game_id,),
    )
async def list_game_achievement_ids(conn, platform_game_id: int) -> list[dict]:
    """id + name of one game's achievements (by id, not by game name)."""
    return await fetch(
        conn,
        "SELECT a.id, a.name FROM achievements a WHERE a.platform_game_id = %s",
        platform_game_id,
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

    total_row = await fetchrow(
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
    rows = await fetch(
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
