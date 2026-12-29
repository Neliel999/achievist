"""Persist a platform SyncResult (issue #102).

The platform layer fetches and returns data; this module — part of the db
layer's write side — is the only place a SyncResult becomes SQL. Transitional
home: the `Platform.sync` adapter in app/platforms/base.py calls it today so
unmigrated platforms keep working; once every platform implements fetch(), the
sync service calls this directly in its own transaction and the adapter goes
away.
"""

from typing import TYPE_CHECKING

from app.db.repositories.achievements import (
    dedupe_stored_achievements,
    get_earned_counts,
    upsert_achievement,
    upsert_user_achievement,
)
from app.db.repositories.games import (
    get_psn_games_missing_trophy_details,
    list_gog_catalog,
    remove_user_game,
    set_gog_client_id,
    upsert_platform_game,
    upsert_user_game,
)

if TYPE_CHECKING:
    from app.platforms.base import KnownSyncState, SyncResult


async def build_fetch_known(conn, platform: str, linked_account_id: int) -> "KnownSyncState":
    """The DB-known state one platform's fetch() needs (see KnownSyncState).

    earned_counts is standard; the psn/gog extras are filled in only for the
    platform whose repositories own those reads — the reads are
    platform-specific, so their orchestration is too. Platform modules never
    call this: the sync layer does, before fetch().
    """
    from app.platforms.base import KnownSyncState

    state = KnownSyncState(earned_counts=await get_earned_counts(conn, linked_account_id))
    if platform == "psn":
        state.psn_games_missing_trophy_details = await get_psn_games_missing_trophy_details(conn)
    elif platform == "gog":
        state.gog_catalog = await list_gog_catalog(conn)
    return state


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
