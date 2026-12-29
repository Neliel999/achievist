"""Persist a platform SyncResult (issue #102).

The platform layer fetches and returns data; this module — part of the db
layer's write side — is the only place a SyncResult becomes SQL. Called by
app/sync.py::run_platform_sync inside the sync service's transaction;
platform modules never call it.
"""

from dataclasses import fields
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
from app.platforms import PLATFORMS
from app.platforms.base import KnownSyncState

if TYPE_CHECKING:
    from app.platforms.base import SyncResult


# Readers for KnownSyncState extra fields, keyed by the dataclass field name.
# Validated at import (below): every key must be an extra field of some
# registered platform's KNOWN_STATE and every such field must have a reader —
# a mismatch is a boot failure, not a per-account sync error.
EXTRA_READERS = {
    "psn_games_missing_trophy_details": get_psn_games_missing_trophy_details,
    "gog_catalog": list_gog_catalog,
}


def _validate_known_state_readers(platforms: dict) -> None:
    declared = {
        f.name
        for cls in platforms.values()
        for f in fields(cls.KNOWN_STATE)
    } - {"earned_counts"}
    missing = declared - set(EXTRA_READERS)
    unknown = set(EXTRA_READERS) - declared
    if missing or unknown:
        raise RuntimeError(
            f"KnownSyncState extra reader mismatch: no reader for {sorted(missing)}, "
            f"reader(s) for undeclared field(s) {sorted(unknown)}; "
            f"EXTRA_READERS keys: {sorted(EXTRA_READERS)}"
        )


_validate_known_state_readers(PLATFORMS)


async def build_fetch_known(conn, platform: str, linked_account_id: int) -> KnownSyncState:
    """The DB-known state one platform's fetch() needs (see Platform.KNOWN_STATE).

    earned_counts is standard; every extra field declared on the platform's
    KNOWN_STATE subclass is filled from EXTRA_READERS. Platform modules never
    call this: the sync layer does, before fetch().
    """
    state = PLATFORMS[platform].KNOWN_STATE(
        earned_counts=await get_earned_counts(conn, linked_account_id),
    )
    for f in fields(state):
        reader = EXTRA_READERS.get(f.name)
        if reader is not None:
            setattr(state, f.name, await reader(conn, linked_account_id))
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
