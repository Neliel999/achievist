"""Cross-aggregate admin maintenance writes (clear/reset/delete sweeps).

The admin tools' reads live in ``app/db/queries/admin.py``; these are the
destructive maintenance actions their refresh/cleanup endpoints trigger.
"""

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


async def delete_platform_games(conn, ids: list[int]) -> None:
    """Delete these game rows (their achievements cascade)."""
    await conn.execute("DELETE FROM platform_games WHERE id = ANY(%s)", (ids,))
