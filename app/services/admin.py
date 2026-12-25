"""Admin enrichment services behind the admin routes: HLTB search and the
refresh triggers.

The handlers in app/routers/admin.py parse request parameters, call one of
these functions and map ServiceError onto HTTP; the upstream lookups and
enrichment kicks live here so they are testable without HTTP
(tests/test_services_admin.py). The user-level art routes delegate to
app/services/art.py instead.
"""

import logging

from functools import partial

from app import hltb as hltb_names
from app import jobs as jobs_mod
from app.db import get_pool
from app.db.repositories import admin as admin_db
from app.services import ServiceError

log = logging.getLogger(__name__)


async def hltb_test(name: str) -> dict:
    """Search HowLongToBeat for `name` and return the closest match."""
    from howlongtobeatpy import HowLongToBeat
    query = hltb_names.clean_name(name)
    try:
        results = await HowLongToBeat(0.0).async_search(query)
    except Exception as e:
        raise ServiceError(502, str(e))
    if not results:
        raise ServiceError(404, f"no results for '{name}' (searched '{query}')")
    best = max(results, key=lambda r: r.similarity)
    return {
        "name": name,
        "searched": query,
        "matched": best.game_name,
        "similarity": best.similarity,
        "main_story": best.main_story,
        "main_extra": best.main_extra,
        "completionist": best.completionist,
    }


async def refresh_exophase() -> None:
    """Clear all Exophase-sourced icons and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await admin_db.clear_exophase_icons(conn)
    jobs_mod.kick_job("exophase_360_icons", jobs_mod.enrich_exophase_360_icons)


async def refresh_hltb() -> None:
    """Reset all HLTB data and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await admin_db.clear_hltb(conn)
    jobs_mod.kick_job("hltb", jobs_mod.enrich_hltb)


async def refresh_igdb(platform: str | None = None) -> None:
    """Re-run IGDB enrichment, resetting `platform`'s failed IDs first."""
    pool = await get_pool()
    if platform:
        async with pool.connection() as conn:
            await admin_db.reset_failed_igdb_ids(conn, platform)
        log.info("Reset failed IGDB lookups for platform=%s", platform)
    jobs_mod.kick_job("igdb", partial(jobs_mod.enrich_igdb, retry_failed=True))


async def refresh_sgdb(force: bool = False) -> None:
    """Re-run SteamGridDB enrichment, re-fetching every cover when `force`."""
    jobs_mod.kick_job("sgdb", partial(jobs_mod.enrich_sgdb, retry_failed=True, force=force))
