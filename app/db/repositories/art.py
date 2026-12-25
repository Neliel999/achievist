"""Cover/portrait/icon art overrides for a platform game."""

from app.db import fetch, fetchrow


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
    row = await fetchrow(
        conn,
        f"UPDATE platform_games SET {column} = %s WHERE id = %s RETURNING id",
        value, platform_game_id,
    )
    return row["id"] if row else None
async def set_sgdb_cover(conn, platform_game_id: int, cover_url: str) -> None:
    await conn.execute(
        "UPDATE platform_games SET sgdb_cover_url = %s WHERE id = %s",
        (cover_url, platform_game_id),
    )


async def clear_sgdb_covers(conn) -> None:
    """Drop every SGDB cover so the next enrichment pass re-fetches all of
    them — used once after switching the SGDB source asset type, since
    existing covers won't otherwise be revisited."""
    await conn.execute(
        "UPDATE platform_games SET sgdb_cover_url = NULL WHERE total_achievements > 0"
    )


async def list_games_missing_sgdb_cover(conn, retry_failed: bool = False, force: bool = False) -> list[dict]:
    """Candidate games for the SGDB cover enrichment pass: everything with
    achievements when force, else the ones with no cover (NULL, or the ''
    failed-marker when retry_failed)."""
    if force:
        return await fetch(
            conn,
            "SELECT id, name FROM platform_games WHERE total_achievements > 0",
        )
    if retry_failed:
        return await fetch(
            conn,
            "SELECT id, name FROM platform_games WHERE (sgdb_cover_url IS NULL OR sgdb_cover_url = '') AND total_achievements > 0",
        )
    return await fetch(
        conn,
        "SELECT id, name FROM platform_games WHERE sgdb_cover_url IS NULL AND total_achievements > 0",
    )
