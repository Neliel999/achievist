"""Persist a platform SyncResult (issue #102).

The platform layer fetches and returns data; this module — part of the db
layer's write side — is the only place a SyncResult becomes SQL. Transitional
home: the `Platform.sync` adapter in app/platforms/base.py calls it today so
unmigrated platforms keep working; once every platform implements fetch(), the
sync service calls this directly in its own transaction and the adapter goes
away.
"""

from typing import TYPE_CHECKING

from app.db.repositories.achievements import upsert_achievement, upsert_user_achievement
from app.db.repositories.games import upsert_platform_game, upsert_user_game

if TYPE_CHECKING:
    from app.platforms.base import SyncResult


async def persist_sync_result(conn, platform: str, linked_account_id: int,
                              result: "SyncResult") -> None:
    """Upsert a fetched SyncResult for one linked account.

    Every game row is upserted (catalog entry + this account's progress).
    A game whose `achievements` list is empty is left untouched below the
    game row — that empty list is the fetch's "unchanged since last sync"
    signal, not "zero achievements".
    """
    for game in result.games:
        pg_id = await upsert_platform_game(
            conn, platform, game.platform_app_id, game.name, game.icon_url,
            game.total_achievements,
            store_id=game.store_id, xbox_pfn=game.xbox_pfn,
            is_360=game.is_360, psn_console=game.psn_console,
        )
        await upsert_user_game(
            conn, linked_account_id, pg_id,
            game.playtime_minutes if game.playtime_minutes is not None else 0,
            game.earned, game.total_achievements, game.last_played_at,
        )
        for ach in game.achievements:
            db_ach_id = await upsert_achievement(
                conn, pg_id, ach.platform_ach_id, ach.name, ach.description,
                ach.icon_url, ach.points, ach.rarity_pct,
            )
            await upsert_user_achievement(
                conn, linked_account_id, db_ach_id, ach.unlocked, ach.unlocked_at,
            )
