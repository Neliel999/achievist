"""Platform game catalog, libraries, IGDB/HLTB/GOG enrichment writes and lookups."""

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
async def list_gog_catalog(conn, linked_account_id: int) -> dict[str, dict]:
    """This account's stored gog platform_games keyed by app_id, with the
    fields gog's fetch() reuses when the row already carries a client id
    (issue #102's KnownSyncState.gog_catalog) — the batched per-account form
    of get_platform_game_by_key("gog", ...) over the account's library."""
    rows = await fetch(
        conn,
        """
        SELECT pg.platform_app_id, pg.name, pg.icon_url, pg.gog_client_id
        FROM platform_games pg
        JOIN user_games ug ON ug.platform_game_id = pg.id
        WHERE pg.platform = 'gog' AND ug.linked_account_id = %s
        """,
        linked_account_id,
    )
    return {r["platform_app_id"]: {
        "gog_client_id": r["gog_client_id"], "name": r["name"], "icon_url": r["icon_url"],
    } for r in rows}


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
async def get_psn_games_missing_trophy_details(conn, linked_account_id: int) -> set[str]:
    """
    npCommunicationIds of THIS account's PSN games with trophies stored under
    a "Trophy <id>" placeholder name. The PSN sync used to read trophies only
    from the per-user endpoint, which carries earned status but no name,
    description or icon, so every trophy it stored looked like this — and its
    "nothing new earned" shortcut would otherwise leave them that way for
    good. Scoped to the linked account since the #102 cutover: each account
    re-fetches its own placeholder games, not every household member's (the
    unscoped read only ever widened the re-fetch set, so this is a pure
    narrowing with no behavior loss).
    """
    rows = await fetch(
        conn,
        """
        SELECT DISTINCT pg.platform_app_id
        FROM platform_games pg
        JOIN achievements a ON a.platform_game_id = pg.id
        JOIN user_games ug ON ug.platform_game_id = pg.id
        WHERE ug.linked_account_id = %s
          AND pg.platform = 'psn'
          AND a.name = 'Trophy ' || a.platform_ach_id
        """,
        linked_account_id,
    )
    return {r["platform_app_id"] for r in rows}


async def platform_game_exists(conn, platform_game_id: int) -> bool:
    return await fetchrow(
        conn, "SELECT id FROM platform_games WHERE id = %s", platform_game_id,
    ) is not None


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
