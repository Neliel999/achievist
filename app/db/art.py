"""Cover/portrait/icon art overrides for a platform game."""

from app.db import _fetchrow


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
    row = await _fetchrow(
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
