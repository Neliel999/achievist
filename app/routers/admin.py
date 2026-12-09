"""Admin enrichment tools: HLTB, IGDB/SteamGridDB lookups and Exophase diagnostics.

Every route here is admin-only. The heavy lifting lives in app/jobs.py (the
enrichment passes) and app/platforms/ (the scrapers); this module only exposes
the manual re-run triggers and the raw-response diagnostics used to debug them.
"""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from app import config, hltb as hltb_names
from app.db import get_pool
from app.db.achievements import (
    list_game_achievement_ids,
    set_achievement_icon,
    upsert_achievement,
    upsert_user_achievement,
)
from app.db.admin import (
    clear_exophase_icons,
    clear_hltb,
    get_xbox_game_id_by_name,
    list_achievements_of_xbox_game_name,
    list_xbox_platform_games,
    reset_failed_igdb_ids,
)
from app.db.art import ART_FIELDS, set_game_art, set_sgdb_cover
from app.db.games import list_xbox_owner_ids
from app.deps import require_admin, require_user
from app.http import make_client
from app.jobs import (
    _enrich_exophase_360_icons,
    _enrich_hltb,
    _enrich_igdb,
    _enrich_sgdb,
)

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/hltb-test")
async def hltb_test(name: str = Query(...), admin: dict = Depends(require_admin)):
    """Test HLTB search for a game name. Use to verify the library works."""
    try:
        from howlongtobeatpy import HowLongToBeat
    except ImportError:
        return {"error": "howlongtobeatpy not installed"}
    query = hltb_names.clean_name(name)
    try:
        results = await HowLongToBeat(0.0).async_search(query)
        if results is None:
            # None means the request failed (site moved, blocked, offline);
            # [] is a genuine no-match. Tell them apart — the enrichment job
            # treats them differently too.
            return {"error": "request failed", "name": name, "searched": query}
        if not results:
            return {"error": "no results", "name": name, "searched": query}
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
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/exophase-origin-debug")
async def exophase_origin_debug(
    game_id: int | None = Query(None),
    player_id: int | None = Query(None),
    environment: str = Query("origin"),
    admin: dict = Depends(require_admin),
):
    """
    Temporary diagnostic: dumps Exophase's raw public API response for a
    given environment (e.g. "origin" for EA, "uplay" for Ubisoft), using the
    already-configured Exophase session (EXOPHASE_PLAYER_ID/EXOPHASE_ACCESS_TOKEN
    — the same ones the Xbox 360 icon-enrichment feature uses).

    With no game_id/player_id: dumps the raw games list for `environment`.
    With ?game_id=&player_id=: dumps the raw "earned achievements" response
    for that game (player_id here is Exophase's per-game master_playerid,
    found in the games-list dump, not our own EXOPHASE_PLAYER_ID).
    """
    from app.platforms.exophase import _API, _BASE_HEADERS

    if not config.EXOPHASE_PLAYER_ID or not config.EXOPHASE_ACCESS_TOKEN:
        return {"error": "EXOPHASE_PLAYER_ID / EXOPHASE_ACCESS_TOKEN not configured."}

    headers = dict(_BASE_HEADERS)
    headers["Cookie"] = f"ACCESS_TOKEN={config.EXOPHASE_ACCESS_TOKEN}"

    async with make_client(timeout=30) as client:
        if game_id and player_id:
            r = await client.get(
                f"{_API}/public/player/{player_id}/game/{game_id}/earned",
                params={"last": 9999999999999},
                headers=headers,
            )
        else:
            r = await client.get(
                f"{_API}/public/player/{config.EXOPHASE_PLAYER_ID}/games",
                params={"page": 1, "environment": environment, "sort": 1, "showHidden": 0, "query": ""},
                headers=headers,
            )
        result = {"status_code": r.status_code}
        try:
            result["body"] = r.json()
        except Exception:
            result["body_text"] = r.text[:2000]
        return result


@router.get("/api/exophase-match-debug")
async def exophase_match_debug(
    exo_slug: str = Query(...),
    page_type: str = Query("achievements"),
    master_playerid: int = Query(...),
    master_id: int = Query(...),
    admin: dict = Depends(require_admin),
):
    """
    Temporary diagnostic: some unlocked achievements aren't showing as
    unlocked after the HTML-parser rewrite, meaning the earned-feed's slug
    doesn't always line up with the achievements page's href-derived slug.
    This reports both slug sets and exactly which earned slugs have no
    matching page award, so the mismatch pattern can be seen directly
    instead of guessed at.
    """
    from app.platforms.exophase import fetch_game_page_awards, fetch_earned

    awards = await fetch_game_page_awards(exo_slug, page_type)
    earned = await fetch_earned(master_playerid, master_id)

    page_slugs = {a["slug"] for a in awards if a.get("slug")}
    earned_slugs = set(earned)

    return {
        "page_award_count": len(awards),
        "earned_count": len(earned),
        "earned_not_matched_in_page": sorted(earned_slugs - page_slugs),
        "page_slugs_sample": sorted(page_slugs)[:15],
        "earned_slugs_sample": sorted(earned_slugs)[:15],
    }


@router.get("/api/exophase-page-debug")
async def exophase_page_debug(
    exo_slug: str = Query(...),
    page_type: str = Query("achievements"),
    admin: dict = Depends(require_admin),
):
    """
    Temporary diagnostic: fetches an Exophase game achievements/challenges
    page and reports what the real scraper (fetch_game_page_awards, the
    HTML-parser-based one actually used by sync) finds, plus a raw HTML
    snippet — to check whether the page renders the achievement grid as
    static HTML at all for a given environment/game.
    """
    from app.platforms.exophase import fetch_game_page_awards, _PAGE_HEADERS

    awards = await fetch_game_page_awards(exo_slug, page_type)

    url = f"https://www.exophase.com/game/{exo_slug}/{page_type}/"
    async with make_client(timeout=30, follow_redirects=True) as client:
        r = await client.get(url, headers=_PAGE_HEADERS)

    text = r.text
    # Find where the achievement grid actually starts, whatever its real
    # class names turn out to be, instead of guessing blind again.
    idx = text.lower().find("award-image")
    if idx == -1:
        idx = text.lower().find("data-tippy-content")
    if idx == -1:
        idx = text.lower().find("achievement")
    context = text[max(0, idx - 200):idx + 2000] if idx != -1 else None

    return {
        "url": url,
        "status_code": r.status_code,
        "awards_found": len(awards),
        "sample_awards": awards[:5],
        "html_length": len(text),
        "found_marker_at": idx if idx != -1 else None,
        "context_around_marker": context,
        "head_snippet": text[:1500] if idx == -1 else None,
    }


@router.post("/api/exophase-refresh", status_code=202)
async def exophase_refresh(admin: dict = Depends(require_admin)):
    """Clear all Exophase-sourced icons and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await clear_exophase_icons(conn)
    asyncio.create_task(_enrich_exophase_360_icons())
    return {"status": "started"}


@router.post("/api/exophase-import-icons")
async def exophase_import_icons(payload: dict, admin: dict = Depends(require_admin)):
    """
    Accept a JSON body {game_name: str, icons: {achievement_name: icon_url}}
    and update matching achievements in the DB.
    """
    from app.platforms.exophase import _to_slug

    game_name = payload.get("game_name", "")
    icons: dict = payload.get("icons") or {}
    if not game_name or not icons:
        return {"error": "game_name and icons required"}

    pool = await get_pool()
    matched = None
    async with pool.connection() as conn:
        rows = await list_achievements_of_xbox_game_name(conn, game_name)

    if not rows:
        # Try slug match, then prefix match (e.g. DB "Guitar Hero III" vs Exophase "Guitar Hero III: Legends of Rock")
        async with pool.connection() as conn:
            all_games = await list_xbox_platform_games(conn)
        db_slug = _to_slug(game_name)
        matched = next((g for g in all_games if _to_slug(g["name"]) == db_slug), None)
        if not matched:
            matched = next((g for g in all_games if db_slug.startswith(_to_slug(g["name"]) + "-") or _to_slug(g["name"]).startswith(db_slug + "-")), None)
        if not matched:
            return {"error": f"No xbox game found matching '{game_name}'"}
        async with pool.connection() as conn:
            rows = await list_game_achievement_ids(conn, matched["id"])

    updated = 0
    created = 0
    slug_icons = {_to_slug(k): v for k, v in icons.items()}

    # Determine platform_game_id for potential inserts
    async with pool.connection() as conn:
        pg_row = await get_xbox_game_id_by_name(conn, game_name)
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
        owner_ids = (await list_xbox_owner_ids(conn, pg_id)) if pg_id else []

    async with pool.connection() as conn:
        existing_slugs = {_to_slug(ach["name"]) for ach in rows}
        for ach in rows:
            icon_url = slug_icons.get(_to_slug(ach["name"]))
            if icon_url:
                await set_achievement_icon(conn, ach["id"], icon_url)
                updated += 1

        # Create achievements that don't exist in DB yet
        if pg_id and owner_ids:
            for name, icon_url in icons.items():
                slug = _to_slug(name)
                if slug not in existing_slugs:
                    synth_id = f"exo-{slug}"
                    ach_id = await upsert_achievement(
                        conn, pg_id, synth_id, name, None, icon_url, None, None
                    )
                    for linked_id in owner_ids:
                        await upsert_user_achievement(conn, linked_id, ach_id, False, None)
                    created += 1

    return {"game_name": game_name, "achievements_found": len(rows), "icons_updated": updated, "achievements_created": created}


@router.post("/api/hltb-refresh", status_code=202)
async def hltb_refresh(admin: dict = Depends(require_admin)):
    """Reset all HLTB data and re-enrich from scratch."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await clear_hltb(conn)
    asyncio.create_task(_enrich_hltb())
    return {"status": "started"}


@router.post("/api/igdb-refresh", status_code=202)
async def igdb_refresh(platform: str | None = None, *, admin: dict = Depends(require_admin)):
    """Re-run IGDB enrichment including previously failed (-1) lookups.
    Pass ?platform=xbox to reset and retry only Xbox games."""
    pool = await get_pool()
    if platform:
        async with pool.connection() as conn:
            await reset_failed_igdb_ids(conn, platform)
        log.info("Reset failed IGDB lookups for platform=%s", platform)
    asyncio.create_task(_enrich_igdb(retry_failed=True))
    return {"status": "started"}


@router.post("/api/sgdb-refresh", status_code=202)
async def sgdb_refresh(force: bool = False, *, admin: dict = Depends(require_admin)):
    """
    Re-run SteamGridDB enrichment. By default only fills in games that don't
    have a cover yet; pass ?force=true to re-fetch every cover from scratch
    (e.g. after a change to which SGDB asset type is preferred).
    """
    asyncio.create_task(_enrich_sgdb(retry_failed=True, force=force))
    return {"status": "started"}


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


@router.get("/api/sgdb-search")
async def sgdb_search(q: str, _user: dict = Depends(require_user)):
    """
    Search SteamGridDB by name or numeric game ID. Returns Heroes (wide banner
    art, no logo — best for full-bleed covers), landscape Grids, vertical
    600x900 Grids (portrait thumbs) and Icons (square game icons), so the UI
    can offer per-field art pickers.
    """
    if not config.SGDB_API_KEY:
        return {"error": "SGDB not configured"}
    headers = {"Authorization": f"Bearer {config.SGDB_API_KEY}"}
    base = "https://www.steamgriddb.com/api/v2"
    async with make_client(timeout=15) as client:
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


@router.post("/api/sgdb-set")
async def sgdb_set(platform_game_id: int, url: str, _user: dict = Depends(require_user)):
    """Manually set the SGDB cover URL for a game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await set_sgdb_cover(conn, platform_game_id, url)
    return {"status": "ok"}


@router.post("/api/art-set")
async def art_set(platform_game_id: int, field: str, url: str, _user: dict = Depends(require_user)):
    """
    Set or reset a per-game art override: field is 'cover', 'portrait' or 'icon'.
    An empty url resets to the automatic default (cover keeps the historic ''
    marker; portrait/icon store NULL so the COALESCE read fallback applies).
    Same pattern as /api/sgdb-set, generalized to all three art fields.
    """
    if field not in ART_FIELDS:
        raise HTTPException(status_code=400, detail="field must be 'cover', 'portrait' or 'icon'")
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="url must be empty (reset) or an http(s) URL")
    pool = await get_pool()
    async with pool.connection() as conn:
        game_id = await set_game_art(conn, platform_game_id, field, url)
    if game_id is None:
        raise HTTPException(status_code=404, detail="game not found")
    return {"status": "ok"}
