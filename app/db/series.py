"""Series aggregate: editorial groupings of games (e.g. "Persona").

Membership is per platform_games row, but the read paths merge member rows
that share a positive igdb_id into one logical game, so a title owned on
several platforms counts once per series entry. A membership can carry
several tags (game_series_tag), and membership writes cascade across every
platform row of the logical game. All SQL lives here; the endpoints are in
app/routers/series.py.
"""

from app.db import _fetch, _fetchrow

SERIES_ENTRY_TYPES = ("main", "spin-off", "remake", "collection")

# Member rows joined to the user's progress, ranked so the "representative"
# row of each logical game (highest completion) can be picked, then merged
# per (series_id, game_key). game_key = the negated canonical_game_id when the
# row is part of a manually grouped deck (negative so a games.id can never
# collide with a positive igdb_id/platform_games id), else the igdb_id when
# known (> 0), else the platform_game's own id — rows without either can't be
# deduped.
_SERIES_MERGED_CTE = """
WITH members AS (
    SELECT
        gs.series_id,
        gs.order_index,
        pg.id            AS platform_game_id,
        pg.platform,
        pg.psn_console,
        pg.name,
        pg.icon_url,
        pg.icon_url_override,
        pg.sgdb_cover_url,
        pg.portrait_cover_url,
        pg.igdb_id,
        pg.total_achievements AS catalog_total,
        COALESCE(-pg.canonical_game_id, NULLIF(pg.igdb_id, -1), pg.id) AS game_key,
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
        -- tags union across every member row of the logical game
        COALESCE((
            SELECT array_agg(DISTINCT t.entry_type ORDER BY t.entry_type)
            FROM game_series_tag t
            JOIN members m2 ON m2.series_id = t.series_id AND m2.platform_game_id = t.game_id
            WHERE m2.series_id = ranked.series_id AND m2.game_key = ranked.game_key
        ), ARRAY[]::text[]) AS entry_types,
        SUM(COALESCE(earned_achievements, 0))                 AS earned,
        SUM(COALESCE(total_achievements, catalog_total))      AS total,
        SUM(playtime_minutes)                                 AS playtime_minutes,
        MAX(last_played_at)                                   AS last_played_at,
        array_agg(DISTINCT platform ORDER BY platform)        AS platforms,
        -- the deck: one entry per member platform row, carrying the console
        -- tag so the UI can render the same per-console badges as the Games tab
        (SELECT jsonb_agg(jsonb_build_object(
                'platform_game_id', r2.platform_game_id,
                'platform', r2.platform,
                'psn_console', r2.psn_console,
                'completion_pct', r2.completion_pct
            ) ORDER BY COALESCE(r2.completion_pct, 0) DESC, r2.platform_game_id)
         FROM ranked r2
         WHERE r2.series_id = ranked.series_id AND r2.game_key = ranked.game_key
        )                                                     AS members
    FROM ranked
    GROUP BY series_id, game_key
)
"""

# All platform rows of one logical game: the given row plus any sharing its
# positive igdb_id or its canonical (deck) group. Membership writes cascade
# across this set so the read-side merge never sees a half-updated game.
GAME_ID_SET_SQL = """
    SELECT m.id FROM platform_games m
    WHERE m.id = %s
       OR (m.igdb_id > 0 AND m.igdb_id = (SELECT igdb_id FROM platform_games WHERE id = %s))
       OR (m.canonical_game_id IS NOT NULL
           AND m.canonical_game_id = (SELECT canonical_game_id FROM platform_games WHERE id = %s))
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
            -- explicit hero art wins; otherwise the first member game's
            -- SGDB cover serves as the card hero
            COALESCE(s.hero_url, fb.cover_url) AS hero_url,
            COUNT(m.game_key) AS game_count,
            COUNT(*) FILTER (WHERE m.total > 0 AND m.earned >= m.total) AS completed_count,
            COALESCE(SUM(m.earned), 0)  AS total_earned,
            COALESCE(SUM(m.total), 0)   AS total_possible,
            CASE WHEN COALESCE(SUM(m.total), 0) > 0
                 THEN ROUND(SUM(m.earned)::numeric / SUM(m.total) * 100, 1)
                 ELSE 0 END AS completion_pct
        FROM series s
        LEFT JOIN merged m ON m.series_id = s.id
        LEFT JOIN LATERAL (
            SELECT rep.sgdb_cover_url AS cover_url
            FROM merged m2
            JOIN ranked rep
              ON rep.series_id = m2.series_id AND rep.game_key = m2.game_key AND rep.rep_rn = 1
            WHERE m2.series_id = s.id AND rep.sgdb_cover_url IS NOT NULL
            ORDER BY m2.order_index, rep.name, m2.game_key
            LIMIT 1
        ) fb ON true
        GROUP BY s.id, s.name, s.slug, s.description, s.icon_url, s.hero_url, fb.cover_url
        ORDER BY s.name, s.id
        """,
        user_id,
    )
    return [
        {**{k: r[k] for k in ("id", "name", "slug", "description", "icon_url", "hero_url")}, **series_agg(r)}
        for r in rows
    ]


async def get_series_by_slug(conn, slug: str) -> dict | None:
    return await _fetchrow(
        conn, "SELECT id, name, slug, description, icon_url, hero_url FROM series WHERE slug = %s", slug,
    )


async def get_series_by_id(conn, series_id: int) -> dict | None:
    return await _fetchrow(
        conn, "SELECT id, name, slug, description, icon_url, hero_url FROM series WHERE id = %s", series_id,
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


async def series_game_rows(conn, user_id: int, series_id: int, entry_type: str | None = None) -> list[dict]:
    """Ordered merged game rows of a series; entry_type scopes only the rows
    (the header aggregates stay series-wide, computed by series_aggregate)."""
    row_filters = ["m.series_id = %s"]
    row_params: list = [series_id]
    if entry_type:
        row_filters.append("m.entry_types @> ARRAY[%s]::text[]")
        row_params.append(entry_type)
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
            m.members,
            m.order_index,
            m.entry_types,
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
        WHERE {" AND ".join(row_filters)}
        ORDER BY m.order_index, rep.name, m.game_key
        """,
        user_id, *row_params,
    )
    return [
        {
            **{k: r[k] for k in (
                "game_key", "platform_game_id", "name", "icon_url", "sgdb_cover_url",
                "igdb_cover_url", "platforms", "order_index", "entry_types",
                "playtime_minutes", "last_played_at",
            )},
            "members": [dict(m) for m in r["members"]],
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


async def create_series(
    conn, name: str, slug: str, description: str | None, icon_url: str | None, hero_url: str | None,
) -> dict:
    return await _fetchrow(
        conn,
        "INSERT INTO series (name, slug, description, icon_url, hero_url) VALUES (%s, %s, %s, %s, %s) "
        "RETURNING id, name, slug, description, icon_url, hero_url, created_at",
        name, slug, description, icon_url, hero_url,
    )


async def update_series(conn, series_id: int, updates: dict) -> dict:
    # keys come only from the caller's literal whitelist, never from input
    sets = ", ".join(f"{k} = %s" for k in updates)
    return await _fetchrow(
        conn,
        f"UPDATE series SET {sets} WHERE id = %s "
        "RETURNING id, name, slug, description, icon_url, hero_url, created_at",
        *updates.values(), series_id,
    )


async def membership_exists(conn, series_id: int, game_id: int) -> bool:
    return (
        await _fetchrow(
            conn, "SELECT 1 FROM game_series WHERE series_id = %s AND game_id = %s", series_id, game_id,
        )
        is not None
    )


async def existing_member_ids(conn, series_id: int, game_ids: list[int]) -> set[int]:
    rows = await _fetch(
        conn,
        "SELECT game_id FROM game_series WHERE series_id = %s AND game_id = ANY(%s)",
        series_id, game_ids,
    )
    return {r["game_id"] for r in rows}


async def next_order_index(conn, series_id: int) -> int:
    row = await _fetchrow(
        conn,
        "SELECT COALESCE(MAX(order_index), -1) + 1 AS next FROM game_series WHERE series_id = %s",
        series_id,
    )
    return row["next"]


async def _insert_membership_tags(conn, series_id: int, game_id: int, entry_types: list[str]) -> None:
    # plain loop: AsyncConnection has no executemany, and the list is <= 4 tags
    for t in entry_types:
        await conn.execute(
            "INSERT INTO game_series_tag (series_id, game_id, entry_type) VALUES (%s, %s, %s)",
            (series_id, game_id, t),
        )


async def insert_membership(conn, series_id: int, game_id: int, order_index: int, entry_types: list[str]) -> None:
    await conn.execute(
        "INSERT INTO game_series (series_id, game_id, order_index) VALUES (%s, %s, %s)",
        (series_id, game_id, order_index),
    )
    await _insert_membership_tags(conn, series_id, game_id, entry_types)


async def logical_game_member_ids(conn, game_id: int) -> list[int]:
    rows = await _fetch(conn, GAME_ID_SET_SQL, game_id, game_id, game_id)
    return [r["id"] for r in rows]


async def set_membership_order(conn, series_id: int, game_id: int, order_index: int) -> None:
    await conn.execute(
        f"UPDATE game_series SET order_index = %s WHERE series_id = %s AND game_id IN ({GAME_ID_SET_SQL})",
        (order_index, series_id, game_id, game_id, game_id),
    )


async def replace_membership_tags(conn, series_id: int, game_id: int, entry_types: list[str]) -> None:
    """Retag a membership, cascading to the same-IGDB/deck platform rows."""
    member_ids = await logical_game_member_ids(conn, game_id)
    await conn.execute(
        f"DELETE FROM game_series_tag WHERE series_id = %s AND game_id IN ({GAME_ID_SET_SQL})",
        (series_id, game_id, game_id, game_id),
    )
    for mid in member_ids:
        await _insert_membership_tags(conn, series_id, mid, entry_types)


async def get_membership(conn, series_id: int, game_id: int) -> dict | None:
    row = await _fetchrow(
        conn,
        "SELECT order_index FROM game_series WHERE series_id = %s AND game_id = %s",
        series_id, game_id,
    )
    if not row:
        return None
    tags = await _fetchrow(
        conn,
        "SELECT array_agg(entry_type ORDER BY entry_type) AS entry_types "
        "FROM game_series_tag WHERE series_id = %s AND game_id = %s",
        series_id, game_id,
    )
    return {"order_index": row["order_index"], "entry_types": tags["entry_types"] or []}


async def delete_membership_cascade(conn, series_id: int, game_id: int) -> int:
    """Delete a membership; returns the number of rows removed.

    Removing one platform row of a game removes the others too, matching the
    read-side merge on igdb_id.
    """
    cur = await conn.execute(
        f"""
        DELETE FROM game_series
        WHERE series_id = %s
          AND game_id IN ({GAME_ID_SET_SQL})
        """,
        (series_id, game_id, game_id, game_id),
    )
    return cur.rowcount


async def get_game_series(conn, platform_game_id: int) -> list[dict]:
    """The series a game belongs to, for the game-detail response.

    A series membership on any platform row of the same logical game (same
    manual deck or same IGDB game) links this game's page too, matching the
    series read merge.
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
          AND (m.id = cur.id
               OR (cur.igdb_id > 0 AND m.igdb_id = cur.igdb_id)
               OR (cur.canonical_game_id IS NOT NULL
                   AND m.canonical_game_id = cur.canonical_game_id))
        ORDER BY s.name
        """,
        platform_game_id,
    )
    return [dict(r) for r in rows]
