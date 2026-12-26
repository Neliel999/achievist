"""Enrichment services behind the admin tools: the manual Exophase icon import.

The handler in app/routers/admin.py only validates the payload and maps
ServiceError to HTTP; the game matching and the DB writes live here.
"""

from app.db import get_pool
from app.db.repositories import achievements as ach_db
from app.db.queries import admin as admin_db
from app.db.repositories import games as games_db
from app.platforms import exophase
from app.services import ServiceError


async def import_exophase_icons(game_name: str, icons: dict) -> dict:
    """
    Apply a {achievement_name: icon_url} map to the achievements of the Xbox
    game called `game_name`, creating rows for names the DB doesn't have yet.
    """
    pool = await get_pool()
    matched = None
    async with pool.connection() as conn:
        rows = await admin_db.list_achievements_of_xbox_game_name(conn, game_name)

    if not rows:
        # Try slug match, then prefix match (e.g. DB "Guitar Hero III" vs Exophase "Guitar Hero III: Legends of Rock")
        async with pool.connection() as conn:
            all_games = await admin_db.list_xbox_platform_games(conn)
        db_slug = exophase.to_slug(game_name)
        matched = next((g for g in all_games if exophase.to_slug(g["name"]) == db_slug), None)
        if not matched:
            matched = next((g for g in all_games if db_slug.startswith(exophase.to_slug(g["name"]) + "-") or exophase.to_slug(g["name"]).startswith(db_slug + "-")), None)
        if not matched:
            raise ServiceError(404, f"No xbox game found matching '{game_name}'")
        async with pool.connection() as conn:
            rows = await ach_db.list_game_achievement_ids(conn, matched["id"])

    updated = 0
    created = 0
    slug_icons = {exophase.to_slug(k): v for k, v in icons.items()}

    # Determine platform_game_id for potential inserts
    async with pool.connection() as conn:
        pg_row = await admin_db.get_xbox_game_id_by_name(conn, game_name)
        if not pg_row and matched:
            pg_id = matched["id"]
        elif pg_row:
            pg_id = pg_row["id"]
        else:
            pg_id = None

        # The account(s) that actually own this game, not just any xbox
        # account. This used to be "SELECT ... LIMIT 1" — the first xbox
        # linked_account by whatever order Postgres felt like, regardless
        # of whether it had ever played this game. In a household with more
        # than one Xbox account that silently attached every newly-created
        # achievement row to the wrong person, whose stats then showed it
        # forever "locked, no data" no matter what the right account had
        # actually earned. A game can also legitimately be owned by more
        # than one family member, so this creates a row for every real owner.
        owner_ids = (await games_db.list_xbox_owner_ids(conn, pg_id)) if pg_id else []

    async with pool.connection() as conn:
        existing_slugs = {exophase.to_slug(ach["name"]) for ach in rows}
        for ach in rows:
            icon_url = slug_icons.get(exophase.to_slug(ach["name"]))
            if icon_url:
                await ach_db.set_achievement_icon(conn, ach["id"], icon_url)
                updated += 1

        # Create achievements that don't exist in DB yet
        if pg_id and owner_ids:
            for name, icon_url in icons.items():
                slug = exophase.to_slug(name)
                if slug not in existing_slugs:
                    synth_id = f"exo-{slug}"
                    ach_id = await ach_db.upsert_achievement(
                        conn, pg_id, synth_id, name, None, icon_url, None, None
                    )
                    for linked_id in owner_ids:
                        await ach_db.upsert_user_achievement(conn, linked_id, ach_id, False, None)
                    created += 1

    return {"game_name": game_name, "achievements_found": len(rows), "icons_updated": updated, "achievements_created": created}
