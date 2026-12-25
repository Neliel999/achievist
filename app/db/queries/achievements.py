"""Achievement library search: the global achievements search screen."""

from app.db import fetch, fetchrow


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
