"""Admin enrichment services behind the admin routes: HLTB search, refresh
triggers, SteamGridDB search and manual art overrides.

The handlers in app/routers/admin.py parse request parameters, call one of
these functions and map ServiceError onto HTTP; the upstream lookups,
enrichment kicks and DB writes live here so they are testable without HTTP
(tests/test_services_admin.py).
"""

import logging

from functools import partial

from app import config
from app import hltb as hltb_names
from app import http as http_mod
from app import jobs as jobs_mod
from app.db import get_pool
from app.db.repositories import admin as admin_db
from app.db.repositories import art as art_db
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


async def _sgdb_art_for(client, headers: dict, base: str, game_id: int) -> dict:
    """Fetch all SGDB asset classes for a game: Heroes + Grids (landscape covers),
    vertical Grids 600x900 (portrait thumbs) and Icons (square game icons)."""
    heroes: list[str] = []
    hr = await client.get(f"{base}/heroes/game/{game_id}", headers=headers, params={"limit": 8})
    if hr.status_code == 200 and hr.json().get("data"):
        heroes = [h["url"] for h in hr.json()["data"]]

    grids: list[str] = []
    for dims in ("460x215", "920x430"):
        gr = await client.get(
            f"{base}/grids/game/{game_id}",
            headers=headers,
            params={"dimensions": dims, "limit": 6},
        )
        if gr.status_code == 200 and gr.json().get("data"):
            grids.extend(g["url"] for g in gr.json()["data"])

    verticals: list[str] = []
    vr = await client.get(
        f"{base}/grids/game/{game_id}",
        headers=headers,
        params={"dimensions": "600x900", "limit": 6},
    )
    if vr.status_code == 200 and vr.json().get("data"):
        verticals = [g["url"] for g in vr.json()["data"]]

    icons: list[str] = []
    ir = await client.get(f"{base}/icons/game/{game_id}", headers=headers, params={"limit": 8})
    if ir.status_code == 200 and ir.json().get("data"):
        icons = [i["url"] for i in ir.json()["data"]]

    return {"heroes": heroes, "grids": grids, "verticals": verticals, "icons": icons}


async def sgdb_search(q: str) -> dict:
    """Search SteamGridDB by name or numeric game ID and fetch art for matches."""
    if not config.SGDB_API_KEY:
        raise ServiceError(500, "SGDB not configured")
    headers = {"Authorization": f"Bearer {config.SGDB_API_KEY}"}
    base = "https://www.steamgriddb.com/api/v2"
    async with http_mod.make_client(timeout=15) as client:
        # If query is a numeric ID, fetch art directly
        if q.strip().isdigit():
            game_id = int(q.strip())
            art = await _sgdb_art_for(client, headers, base, game_id)
            return {"games": [{"id": game_id, "name": f"Game ID {game_id}", **art}]}

        resp = await client.get(f"{base}/search/autocomplete/{q}", headers=headers)
        if resp.status_code != 200:
            return {"games": []}
        games = resp.json().get("data") or []
        results = []
        for game in games[:5]:
            art = await _sgdb_art_for(client, headers, base, game["id"])
            results.append({"id": game["id"], "name": game["name"], **art})
        return {"games": results}


async def set_sgdb_cover(platform_game_id: int, url: str) -> None:
    """Manually set the SGDB cover URL for a game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await art_db.set_sgdb_cover(conn, platform_game_id, url)


async def set_game_art(platform_game_id: int, field: str, url: str) -> None:
    """Set or reset one per-game art override (`cover`, `portrait` or `icon`)."""
    if field not in art_db.ART_FIELDS:
        raise ServiceError(400, "field must be 'cover', 'portrait' or 'icon'")
    if url and not url.lower().startswith(("http://", "https://")):
        raise ServiceError(400, "url must be empty (reset) or an http(s) URL")
    pool = await get_pool()
    async with pool.connection() as conn:
        game_id = await art_db.set_game_art(conn, platform_game_id, field, url)
    if game_id is None:
        raise ServiceError(404, "game not found")
