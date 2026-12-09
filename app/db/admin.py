"""Admin/ops maintenance, Xbox dedupe tooling and diagnostics queries."""

from app.db import _fetch, _fetchrow


async def clear_exophase_icons(conn) -> None:
    """Drop every Exophase-sourced icon so the enrichment pass refetches them."""
    await conn.execute(
        "UPDATE achievements SET icon_url = NULL "
        "WHERE icon_url LIKE '%exophase%'"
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
async def list_xbox_platform_games(conn) -> list[dict]:
    """id + name of every Xbox game, for slug/prefix matching by hand."""
    return await _fetch(conn, "SELECT id, name FROM platform_games WHERE platform = 'xbox'")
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


async def get_xbox_game_id_by_name(conn, name: str) -> dict | None:
    """The id of the Xbox game stored under exactly this name, if any."""
    return await _fetchrow(
        conn,
        "SELECT id FROM platform_games WHERE platform = 'xbox' AND name = %s",
        name,
    )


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
