"""Canonical games: cross-platform grouping, its suggestions and dismissals."""

from app.db import fetch, fetchrow
from app.db.repositories.games import delete_orphan_games


# Grouping is only ever a user action: sync and enrichment never touch
# canonical_game_id. A `games` row is global (shared by every user who owns
# the linked platform entries); callers check ownership against the caller's
# library first.


async def group_games(conn, user_id: int, ids: list[int]) -> int:
    """Link every platform game in `ids` to one canonical game.

    `ids` must already be validated (owned by user_id, >= 2 distinct). An
    existing group among them is reused (the lowest id), merging the rest
    into it; otherwise a new canonical game is created, named after the
    representative entry (highest completion, then most playtime).
    """
    existing = await fetch(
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
        rows = await fetch(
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
        target = await fetchrow(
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


async def get_grouping_suggestion_rows(conn, user_id: int) -> list[dict]:
    """The user's platform entries, with what grouping needs to compare them."""
    return await fetch(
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
    return await fetch(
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
