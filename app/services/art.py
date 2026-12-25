"""User-level art services: SteamGridDB search and the manual art overrides.

The sgdb-search/sgdb-set/art-set routes are user-level (any signed-in family
member); they live here, separate from the admin-only enrichment triggers in
app/services/admin.py, so the permission boundary is visible in the module
layout. DB writes go through app/db/repositories/art.py and the SGDB lookups
through app.http, so tests monkeypatch either where they are defined
(tests/test_services_art.py).
"""

from urllib.parse import quote

from app import config
from app import http as http_mod
from app.db import get_pool
from app.db.repositories import art as art_db
from app.services import ServiceError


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

        # Encode the query into a single path segment: a name containing
        # / ? or # would otherwise alter the upstream URL, and ../ could
        # steer the request (under our API key) to other SGDB endpoints.
        resp = await client.get(
            f"{base}/search/autocomplete/{quote(q, safe='')}", headers=headers
        )
        if resp.status_code != 200:
            return {"games": []}
        games = resp.json().get("data") or []
        results = []
        for game in games[:5]:
            art = await _sgdb_art_for(client, headers, base, game["id"])
            results.append({"id": game["id"], "name": game["name"], **art})
        return {"games": results}


def _require_http_url(url: str) -> None:
    """Reject anything but an empty reset or an http(s) URL (art-set rule)."""
    if url and not url.lower().startswith(("http://", "https://")):
        raise ServiceError(400, "url must be empty (reset) or an http(s) URL")


async def set_sgdb_cover(platform_game_id: int, url: str) -> None:
    """Manually set the SGDB cover URL for a game (empty resets it)."""
    _require_http_url(url)
    pool = await get_pool()
    async with pool.connection() as conn:
        await art_db.set_sgdb_cover(conn, platform_game_id, url)


async def set_game_art(platform_game_id: int, field: str, url: str) -> None:
    """Set or reset one per-game art override (`cover`, `portrait` or `icon`)."""
    if field not in art_db.ART_FIELDS:
        raise ServiceError(400, "field must be 'cover', 'portrait' or 'icon'")
    _require_http_url(url)
    pool = await get_pool()
    async with pool.connection() as conn:
        game_id = await art_db.set_game_art(conn, platform_game_id, field, url)
    if game_id is None:
        raise ServiceError(404, "game not found")
