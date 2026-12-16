"""Background enrichment jobs and the scheduler that runs them.

DB- and HTTP-facing only: nothing here takes a FastAPI request object, so these
run the same whether they are scheduled at boot, fired by asyncio.create_task()
from a sync run, or triggered by an admin route.
"""

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import backup, config, hltb
from app.db import _fetch, get_pool
from app.db.art import set_sgdb_cover
from app.db.games import copy_hltb_within_decks, set_igdb_aliases, set_igdb_id, update_hltb, upsert_igdb_game
from app.db.users import delete_expired_sessions
from app.http import make_client

log = logging.getLogger(__name__)

_scheduler = AsyncIOScheduler()


async def _enrich_igdb(retry_failed: bool = False) -> None:
    """Fetch IGDB cover art for games that don't have it yet (parallel with semaphore)."""
    if not config.IGDB_CLIENT_ID or not config.IGDB_CLIENT_SECRET:
        return
    from app.igdb import search_cover
    pool = await get_pool()
    async with pool.connection() as conn:
        if retry_failed:
            rows = await _fetch(
                conn,
                "SELECT id, name, platform FROM platform_games WHERE (igdb_id IS NULL OR igdb_id = -1) AND total_achievements > 0",
            )
        else:
            rows = await _fetch(
                conn,
                "SELECT id, name, platform FROM platform_games WHERE igdb_id IS NULL AND total_achievements > 0",
            )
    log.info("IGDB enrichment: %d games to look up", len(rows))
    sem = asyncio.Semaphore(5)

    async def _lookup(row):
        async with sem:
            try:
                result = await search_cover(row["name"], row["platform"])
                if result:
                    igdb_id, cover_url = result
                    async with pool.connection() as conn:
                        await upsert_igdb_game(conn, igdb_id, row["name"], cover_url)
                        await set_igdb_id(conn, row["id"], igdb_id)
                    log.info("IGDB cover found for '%s'", row["name"])
                else:
                    async with pool.connection() as conn:
                        await conn.execute(
                            "UPDATE platform_games SET igdb_id = -1 WHERE id = %s", (row["id"],)
                        )
                await asyncio.sleep(config.REQUEST_DELAY_SECONDS)
            except Exception:
                log.exception("IGDB lookup failed for %s", row["name"])

    await asyncio.gather(*[_lookup(row) for row in rows])


async def _enrich_igdb_aliases() -> None:
    """Cache IGDB alternative names for matched games (feeds grouping suggestions)."""
    if not config.IGDB_CLIENT_ID or not config.IGDB_CLIENT_SECRET:
        return
    from app.igdb import fetch_aliases
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await _fetch(
            conn,
            """
            SELECT id FROM igdb_games
            WHERE aliases_fetched_at IS NULL
              AND id IN (SELECT igdb_id FROM platform_games WHERE igdb_id > 0)
            """,
        )
    log.info("IGDB alias enrichment: %d games to look up", len(rows))
    sem = asyncio.Semaphore(5)

    async def _lookup(row):
        async with sem:
            try:
                names = await fetch_aliases(row["id"])
                async with pool.connection() as conn:
                    await set_igdb_aliases(conn, row["id"], names)
                    await conn.commit()
                await asyncio.sleep(config.REQUEST_DELAY_SECONDS)
            except Exception:
                # Left unstamped, so the next run looks again.
                log.exception("IGDB alias lookup failed for %s", row["id"])

    await asyncio.gather(*[_lookup(row) for row in rows])


async def _enrich_sgdb(retry_failed: bool = False, force: bool = False) -> None:
    """Fetch SteamGridDB landscape cover art for games that don't have it yet."""
    if not config.SGDB_API_KEY:
        return
    from app.sgdb import search_grid
    pool = await get_pool()
    async with pool.connection() as conn:
        if force:
            # Re-fetch everything, including games that already have a cover —
            # used once after switching the SGDB source from Grids to Heroes,
            # since existing covers won't otherwise be revisited.
            await conn.execute(
                "UPDATE platform_games SET sgdb_cover_url = NULL WHERE total_achievements > 0"
            )
            rows = await _fetch(
                conn,
                "SELECT id, name FROM platform_games WHERE total_achievements > 0",
            )
        elif retry_failed:
            rows = await _fetch(
                conn,
                "SELECT id, name FROM platform_games WHERE (sgdb_cover_url IS NULL OR sgdb_cover_url = '') AND total_achievements > 0",
            )
        else:
            rows = await _fetch(
                conn,
                "SELECT id, name FROM platform_games WHERE sgdb_cover_url IS NULL AND total_achievements > 0",
            )
    log.info("SGDB enrichment: %d games to look up", len(rows))
    sem = asyncio.Semaphore(3)

    async def _lookup(row):
        async with sem:
            try:
                url = await search_grid(row["name"])
                async with pool.connection() as conn:
                    await set_sgdb_cover(conn, row["id"], url or "")
                if url:
                    log.info("SGDB cover found for '%s'", row["name"])
                await asyncio.sleep(config.REQUEST_DELAY_SECONDS)
            except Exception:
                log.exception("SGDB lookup failed for %s", row["name"])

    await asyncio.gather(*[_lookup(row) for row in rows])


async def _enrich_hltb() -> None:
    """Fetch How Long To Beat times for games that don't have them yet (parallel with semaphore).

    Lookups are per deck, not per platform entry: all entries of one
    canonical game are the same game on HLTB, so one match is written to
    every member row and the members never diverge.
    """
    pool = await get_pool()
    async with pool.connection() as conn:
        # Members that joined a deck which already has figures copy them
        # instead of being searched again.
        await copy_hltb_within_decks(conn)
        rows = await _fetch(
            conn,
            """SELECT pg.id, pg.canonical_game_id, COALESCE(g.name, pg.name) AS name
               FROM platform_games pg
               LEFT JOIN games g ON g.id = pg.canonical_game_id
               WHERE pg.hltb_main IS NULL AND pg.total_achievements > 0
               ORDER BY pg.id""",
        )

    decks: dict[int, list[dict]] = {}
    for row in rows:
        decks.setdefault(row["canonical_game_id"] or -row["id"], []).append(row)

    log.info("HLTB enrichment: %d games in %d decks to look up", len(rows), len(decks))
    # One client per run: it caches the HLTB auth token, so N lookups cost one
    # init request instead of N (the init endpoint rate-limits bursts).
    client = hltb.HLTBClient()
    sem = asyncio.Semaphore(3)

    async def _lookup(group):
        async with sem:
            row = group[0]
            try:
                query = hltb.clean_name(row["name"])
                results = await client.search(query)
                if results is None:
                    # None means the request itself failed, as opposed to []
                    # for a genuine no-match. Writing -1 here would make the
                    # failure permanent (the query only picks up hltb_main IS
                    # NULL rows), so leave it NULL and retry on the next
                    # boot/sync run instead.
                    log.warning(
                        "HLTB lookup request failed for %s (searched: %s) — left NULL, will retry on next run",
                        row["name"], query,
                    )
                    return
                if not results:
                    log.info("HLTB no results for: %s (searched: %s)", row["name"], query)
                    async with pool.connection() as conn:
                        for member in group:
                            await update_hltb(conn, member["id"], -1, None, None)
                    return
                best = max(results, key=lambda r: r.similarity)
                log.info("HLTB best match for '%s': '%s' (sim=%.2f)", row["name"], best.game_name, best.similarity)
                main = float(best.main_story) if best.main_story and best.main_story > 0 else None
                extra = float(best.main_extra) if best.main_extra and best.main_extra > 0 else None
                complete = float(best.completionist) if best.completionist and best.completionist > 0 else None
                async with pool.connection() as conn:
                    for member in group:
                        await update_hltb(conn, member["id"], main or -1, extra, complete)
                await asyncio.sleep(config.REQUEST_DELAY_SECONDS)
            except Exception:
                log.exception("HLTB lookup failed for %s", row["name"])

    await asyncio.gather(*[_lookup(group) for group in decks.values()])


async def _enrich_exophase_360_icons() -> None:
    """Fetch Xbox 360 achievement icons from Exophase (earned + locked via page scrape)."""
    if not config.EXOPHASE_PLAYER_ID:
        return

    from app.platforms.exophase import (
        _EXOPHASE_TITLE_ALIASES,
        _to_slug,
        fetch_earned_icons,
        fetch_games_list,
    )

    access_token = config.EXOPHASE_ACCESS_TOKEN
    if not access_token:
        log.warning("Exophase: EXOPHASE_ACCESS_TOKEN not set; skipping enrichment")
        return

    pool = await get_pool()
    async with make_client(timeout=30) as client:
        try:
            exo_games = await fetch_games_list(client, config.EXOPHASE_PLAYER_ID, access_token)
        except Exception:
            log.exception("Exophase games list fetch failed")
            return

        # Build title→exo_game map for ALL games
        exo_by_title: dict[str, dict] = {}
        for g in exo_games:
            exo_by_title[_to_slug(g["title"])] = g

        if not exo_by_title:
            return

        # Find ALL Xbox achievements without icons (earned and locked)
        async with pool.connection() as conn:
            rows = await _fetch(
                conn,
                """
                SELECT a.id, a.name, pg.name AS game_name
                FROM achievements a
                JOIN platform_games pg ON pg.id = a.platform_game_id
                WHERE pg.platform = 'xbox' AND a.icon_url IS NULL
                """,
            )

        if not rows:
            log.info("Exophase enrichment: no Xbox achievements missing icons")
            return

        log.info("Exophase enrichment: %d Xbox achievements missing icons", len(rows))

        # Group achievements by game name
        by_game: dict[str, list[dict]] = {}
        for row in rows:
            by_game.setdefault(row["game_name"], []).append(row)

        updated = 0
        for game_name, achs in by_game.items():
            db_slug = _to_slug(game_name)
            exo_slug = _EXOPHASE_TITLE_ALIASES.get(db_slug, db_slug)
            exo_game = exo_by_title.get(exo_slug)
            if not exo_game:
                continue

            try:
                icons = await fetch_earned_icons(
                    exo_game["master_playerid"], exo_game["master_id"]
                )
            except Exception:
                log.exception("Exophase earned fetch failed for %s", game_name)
                continue

            if not icons:
                continue

            await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

            async with pool.connection() as conn:
                for ach in achs:
                    slug = _to_slug(ach["name"])
                    icon_url = icons.get(slug)
                    if icon_url:
                        await conn.execute(
                            "UPDATE achievements SET icon_url = %s WHERE id = %s",
                            (icon_url, ach["id"]),
                        )
                        updated += 1

        log.info("Exophase enrichment: updated %d achievement icons", updated)


async def _purge_expired_sessions() -> None:
    """Daily, and once at boot so an install that has been running for months
    without this doesn't wait a day for its first sweep."""
    try:
        pool = await get_pool()
        async with pool.connection() as conn:
            removed = await delete_expired_sessions(conn)
        if removed:
            log.info("Purged %d expired session(s)", removed)
    except Exception as e:
        # A failed sweep must never take the scheduler down with it; the rows
        # are inert either way and the next run will pick them up.
        log.warning("Expired-session purge failed: %s", e)


def schedule_jobs(scheduler) -> None:
    """Register the periodic jobs on `scheduler`; starting it is not our call.

    Kept separate from register_jobs() so the job set can be inspected without
    starting a timer (tests/test_jobs.py) and so scheduling stays independent of
    the one-off boot sweep.
    """
    # Deferred import: app.sync imports this module for its post-sync enrichment
    # tasks, so importing app.sync at module level here would be circular.
    from app.sync import run_sync

    scheduler.add_job(_purge_expired_sessions, "interval", hours=24)
    scheduler.add_job(run_sync, "interval", hours=config.SYNC_INTERVAL_HOURS)
    scheduler.add_job(backup.create_backup_safe, "interval", hours=config.BACKUP_INTERVAL_HOURS)


async def register_jobs() -> None:
    """Run the boot sweep, then schedule the periodic jobs and start up."""
    await _purge_expired_sessions()
    schedule_jobs(_scheduler)
    _scheduler.start()


def shutdown() -> None:
    """Stop the scheduler; an in-flight job is abandoned rather than awaited."""
    _scheduler.shutdown(wait=False)
