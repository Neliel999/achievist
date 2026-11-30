"""Series aggregate: editorial groupings of games (e.g. "Persona").

Membership is per platform_games row, but the read paths merge member rows
that share a positive igdb_id into one logical game, so a title owned on
several platforms counts once per series entry. All SQL lives here; the
endpoints are in app/routers/series.py.
"""

from app.db import _fetch, _fetchrow

SERIES_ENTRY_TYPES = ("main", "spin-off", "remake", "collection")

# Member rows joined to the user's progress, ranked so the "representative"
# row of each logical game (highest completion) can be picked, then merged
# per (series_id, game_key). game_key = igdb_id when known (> 0), else the
# platform_game's own id — rows without an IGDB match can't be deduped.
_SERIES_MERGED_CTE = """
WITH members AS (
    SELECT
        gs.series_id,
        gs.order_index,
        gs.entry_type,
        pg.id            AS platform_game_id,
        pg.platform,
        pg.name,
        pg.icon_url,
        pg.icon_url_override,
        pg.sgdb_cover_url,
        pg.portrait_cover_url,
        pg.igdb_id,
        pg.total_achievements AS catalog_total,
        COALESCE(NULLIF(pg.igdb_id, -1), pg.id) AS game_key,
        ug.earned_achievements,
        ug.total_achievements,
        ug.completion_pct,
        ug.playtime_minutes,
        ug.last_played_at
    FROM game_series gs
    JOIN platform_games pg ON pg.id = gs.game_id
    LEFT JOIN user_games ug
           ON ug.platform_game_id = pg.id
          AND ug.linked_account_id IN (SELECT id FROM linked_accounts WHERE user_id = %s)
),
ranked AS (
    SELECT m.*,
           ROW_NUMBER() OVER (
               PARTITION BY m.series_id, m.game_key
               ORDER BY COALESCE(m.completion_pct, 0) DESC, m.platform_game_id
           ) AS rep_rn
    FROM members m
),
merged AS (
    SELECT
        series_id,
        game_key,
        MIN(order_index) AS order_index,
        (array_agg(entry_type ORDER BY order_index, platform_game_id))[1] AS entry_type,
        SUM(COALESCE(earned_achievements, 0))                 AS earned,
        SUM(COALESCE(total_achievements, catalog_total))      AS total,
        SUM(playtime_minutes)                                 AS playtime_minutes,
        MAX(last_played_at)                                   AS last_played_at,
        array_agg(DISTINCT platform ORDER BY platform)        AS platforms
    FROM ranked
    GROUP BY series_id, game_key
)
"""


def series_agg(row) -> dict:
    return {
        "game_count": int(row["game_count"] or 0),
        "completed_count": int(row["completed_count"] or 0),
        "total_earned": int(row["total_earned"] or 0),
        "total_possible": int(row["total_possible"] or 0),
        "completion_pct": float(row["completion_pct"] or 0),
    }


async def list_series(conn, user_id: int) -> list[dict]:
    rows = await _fetch(
        conn,
        f"""
        {_SERIES_MERGED_CTE}
        SELECT
            s.id, s.name, s.slug, s.description, s.icon_url,
            COUNT(m.game_key) AS game_count,
            COUNT(*) FILTER (WHERE m.total > 0 AND m.earned >= m.total) AS completed_count,
            COALESCE(SUM(m.earned), 0)  AS total_earned,
            COALESCE(SUM(m.total), 0)   AS total_possible,
            CASE WHEN COALESCE(SUM(m.total), 0) > 0
                 THEN ROUND(SUM(m.earned)::numeric / SUM(m.total) * 100, 1)
                 ELSE 0 END AS completion_pct
        FROM series s
        LEFT JOIN merged m ON m.series_id = s.id
        GROUP BY s.id
        ORDER BY s.name, s.id
        """,
        user_id,
    )
    return [
        {**{k: r[k] for k in ("id", "name", "slug", "description", "icon_url")}, **series_agg(r)}
        for r in rows
    ]


async def get_series_by_slug(conn, slug: str) -> dict | None:
    return await _fetchrow(
        conn, "SELECT id, name, slug, description, icon_url FROM series WHERE slug = %s", slug,
    )


async def get_series_by_id(conn, series_id: int) -> dict | None:
    return await _fetchrow(
        conn, "SELECT id, name, slug, description, icon_url FROM series WHERE id = %s", series_id,
    )


async def series_aggregate(conn, user_id: int, series_id: int) -> dict:
    agg = await _fetchrow(
        conn,
        f"""
        {_SERIES_MERGED_CTE}
        SELECT
            COUNT(*) AS game_count,
            COUNT(*) FILTER (WHERE total > 0 AND earned >= total) AS completed_count,
            COALESCE(SUM(earned), 0) AS total_earned,
            COALESCE(SUM(total), 0)  AS total_possible,
            CASE WHEN COALESCE(SUM(total), 0) > 0
                 THEN ROUND(SUM(earned)::numeric / SUM(total) * 100, 1)
                 ELSE 0 END AS completion_pct
        FROM merged
        WHERE series_id = %s
        """,
        user_id, series_id,
    )
    return series_agg(agg)


async def series_game_rows(conn, user_id: int, series_id: int) -> list[dict]:
    rows = await _fetch(
        conn,
        f"""
        {_SERIES_MERGED_CTE}
        SELECT
            m.game_key,
            rep.platform_game_id,
            rep.name,
            COALESCE(rep.icon_url_override, rep.icon_url) AS icon_url,
            rep.sgdb_cover_url,
            COALESCE(rep.portrait_cover_url, ig.cover_url) AS igdb_cover_url,
            m.platforms,
            m.order_index,
            m.entry_type,
            m.earned,
            m.total,
            m.playtime_minutes,
            m.last_played_at,
            CASE WHEN m.total > 0
                 THEN ROUND(m.earned::numeric / m.total * 100, 1)
                 ELSE 0 END AS completion_pct
        FROM merged m
        JOIN ranked rep
          ON rep.series_id = m.series_id AND rep.game_key = m.game_key AND rep.rep_rn = 1
        LEFT JOIN igdb_games ig ON ig.id = rep.igdb_id AND rep.igdb_id > 0
        WHERE m.series_id = %s
        ORDER BY m.order_index, rep.name, m.game_key
        """,
        user_id, series_id,
    )
    return [
        {
            **{k: r[k] for k in (
                "game_key", "platform_game_id", "name", "icon_url", "sgdb_cover_url",
                "igdb_cover_url", "platforms", "order_index", "entry_type",
                "playtime_minutes", "last_played_at",
            )},
            "earned_achievements": int(r["earned"] or 0),
            "total_achievements": int(r["total"] or 0),
            "completion_pct": float(r["completion_pct"] or 0),
        }
        for r in rows
    ]


async def slug_in_use(conn, slug: str, exclude_id: int | None = None) -> bool:
    if exclude_id is None:
        return await _fetchrow(conn, "SELECT id FROM series WHERE slug = %s", slug) is not None
    return (
        await _fetchrow(
            conn, "SELECT id FROM series WHERE slug = %s AND id <> %s", slug, exclude_id,
        )
        is not None
    )


async def create_series(conn, name: str, slug: str, description: str | None, icon_url: str | None) -> dict:
    return await _fetchrow(
        conn,
        "INSERT INTO series (name, slug, description, icon_url) VALUES (%s, %s, %s, %s) "
        "RETURNING id, name, slug, description, icon_url, created_at",
        name, slug, description, icon_url,
    )


async def update_series(conn, series_id: int, updates: dict) -> dict:
    # keys come only from the caller's literal whitelist, never from input
    sets = ", ".join(f"{k} = %s" for k in updates)
    return await _fetchrow(
        conn,
        f"UPDATE series SET {sets} WHERE id = %s "
        "RETURNING id, name, slug, description, icon_url, created_at",
        *updates.values(), series_id,
    )


async def membership_exists(conn, series_id: int, game_id: int) -> bool:
    return (
        await _fetchrow(
            conn, "SELECT 1 FROM game_series WHERE series_id = %s AND game_id = %s", series_id, game_id,
        )
        is not None
    )


async def next_order_index(conn, series_id: int) -> int:
    row = await _fetchrow(
        conn,
        "SELECT COALESCE(MAX(order_index), -1) + 1 AS next FROM game_series WHERE series_id = %s",
        series_id,
    )
    return row["next"]


async def insert_membership(conn, series_id: int, game_id: int, order_index: int, entry_type: str) -> dict:
    return await _fetchrow(
        conn,
        "INSERT INTO game_series (series_id, game_id, order_index, entry_type) "
        "VALUES (%s, %s, %s, %s) RETURNING series_id, game_id, order_index, entry_type",
        series_id, game_id, order_index, entry_type,
    )


async def delete_membership_cascade(conn, series_id: int, game_id: int) -> int:
    """Delete a membership; returns the number of rows removed.

    Removing one platform row of a game removes the others too, matching the
    read-side merge on igdb_id.
    """
    cur = await conn.execute(
        """
        DELETE FROM game_series
        WHERE series_id = %s
          AND game_id IN (
              SELECT m.id
              FROM platform_games m
              WHERE m.id = %s
                 OR (m.igdb_id > 0
                     AND m.igdb_id = (SELECT igdb_id FROM platform_games WHERE id = %s))
          )
        """,
        (series_id, game_id, game_id),
    )
    return cur.rowcount


async def get_game_series(conn, platform_game_id: int) -> list[dict]:
    """The series a game belongs to, for the game-detail response.

    A series membership on any platform row of the same IGDB game links this
    game's page too, matching the series read merge.
    """
    rows = await _fetch(
        conn,
        """
        SELECT DISTINCT s.id, s.name, s.slug
        FROM series s
        JOIN game_series gs ON gs.series_id = s.id
        JOIN platform_games m ON m.id = gs.game_id
        CROSS JOIN platform_games cur
        WHERE cur.id = %s
          AND (m.id = cur.id OR (cur.igdb_id > 0 AND m.igdb_id = cur.igdb_id))
        ORDER BY s.name
        """,
        platform_game_id,
    )
    return [dict(r) for r in rows]
