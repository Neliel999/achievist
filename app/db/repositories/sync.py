"""Persist a platform SyncResult (issue #102).

The platform layer fetches and returns data; this module — the db layer's
write side — is the only place a SyncResult becomes SQL. Called by
app/sync.py::run_platform_sync inside the sync service's transaction;
platform modules never call it. The read side (the DB-known state handed to
fetch()) lives in app/db/repositories/known_state.py.
"""

from typing import TYPE_CHECKING

from app.db.repositories.achievements import (
    dedupe_stored_achievements,
    upsert_achievement,
    upsert_user_achievement,
)
from app.db.repositories.games import (
    remove_user_game,
    set_gog_client_id,
    upsert_platform_game,
    upsert_user_game,
)

if TYPE_CHECKING:
    from app.platforms.base import SyncResult


async def persist_sync_result(conn, platform: str, linked_account_id: int,
                              result: "SyncResult", *, dedupe: bool = False) -> None:
    """Upsert a fetched SyncResult for one linked account.

    Every game row is upserted (catalog entry + this account's progress).
    A game whose `achievements` list is empty is left untouched below the
    game row — that empty list is the fetch's "unchanged since last sync"
    signal, not "zero achievements". With dedupe=True (exophase-backed
    platforms), duplicate achievement rows are collapsed per game — cheap and
    network-free, and it runs even for skipped games so pre-dedupe_awards()
    leftovers still get cleaned up, exactly like the pre-#102 platform bodies.
    Games in removed_platform_app_ids (they left the account's library) get
    their user_games rows deleted.
    """
    for game in result.games:
        pg_id = await upsert_platform_game(
            conn, platform, game.platform_app_id, game.name, game.icon_url,
            game.total_achievements,
            store_id=game.store_id, xbox_pfn=game.xbox_pfn,
            is_360=game.is_360, psn_console=game.psn_console,
        )
        if game.gog_client_id is not None:
            await set_gog_client_id(conn, pg_id, game.gog_client_id)
        await upsert_user_game(
            conn, linked_account_id, pg_id,
            game.playtime_minutes if game.playtime_minutes is not None else 0,
            game.earned, game.total_achievements, game.last_played_at,
        )
        if dedupe:
            await dedupe_stored_achievements(conn, pg_id)
        for ach in game.achievements:
            db_ach_id = await upsert_achievement(
                conn, pg_id, ach.platform_ach_id, ach.name, ach.description,
                ach.icon_url, ach.points, ach.rarity_pct,
            )
            await upsert_user_achievement(
                conn, linked_account_id, db_ach_id, ach.unlocked, ach.unlocked_at,
            )
    for app_id in result.removed_platform_app_ids:
        await remove_user_game(conn, linked_account_id, platform, app_id)
