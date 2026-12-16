"""Series routes: editorial groupings of games (e.g. "Persona"), curated manually.

Reads are for any logged-in user, writes are admin-only. The queries live in
app/db/series.py; the static /api/series collection route is declared before
/api/series/{slug} (asserted in tests/test_route_inventory.py).
"""

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import get_pool
from app.db import series as series_db
from app.db.games import platform_game_exists
from app.deps import require_admin, require_user

router = APIRouter()

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "series"


def _validate_image_url(field: str, url) -> str | None:
    url = (url or "").strip() or None
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail=f"{field} must be an http(s) URL or empty")
    return url


def _validate_entry_types(payload: dict) -> list[str]:
    """entry_types must be a non-empty list of known tags; defaults to ['main']."""
    raw = payload.get("entry_types")
    if raw is None:
        return ["main"]
    if (
        not isinstance(raw, list)
        or not raw
        or any(not isinstance(t, str) or t not in series_db.SERIES_ENTRY_TYPES for t in raw)
    ):
        raise HTTPException(
            status_code=400,
            detail=f"entry_types must be a non-empty list of: {', '.join(series_db.SERIES_ENTRY_TYPES)}",
        )
    return list(dict.fromkeys(raw))


def _validate_order_index(payload: dict) -> int | None:
    order_index = payload.get("order_index")
    if order_index is not None and (not isinstance(order_index, int) or isinstance(order_index, bool)):
        raise HTTPException(status_code=400, detail="order_index must be an int")
    return order_index


@router.get("/api/series")
async def list_series(user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        return await series_db.list_series(conn, user["id"])


@router.get("/api/series/{slug}")
async def series_detail(
    slug: str,
    entry_type: str | None = Query(None, pattern="^(main|spin-off|remake|collection)$"),
    user: dict = Depends(require_user),
):
    pool = await get_pool()
    async with pool.connection() as conn:
        series = await series_db.get_series_by_slug(conn, slug)
        if not series:
            raise HTTPException(status_code=404, detail="Series not found")
        agg = await series_db.series_aggregate(conn, user["id"], series["id"])
        games = await series_db.series_game_rows(conn, user["id"], series["id"], entry_type)
    return {**dict(series), **agg, "games": games}


@router.post("/api/series", status_code=201)
async def create_series(payload: dict, _admin: dict = Depends(require_admin)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    slug = (payload.get("slug") or "").strip() or _slugify(name)
    if not _SLUG_RE.match(slug):
        raise HTTPException(status_code=400, detail="slug must be lowercase hyphenated (e.g. 'persona')")
    description = (payload.get("description") or "").strip() or None
    icon_url = _validate_image_url("icon_url", payload.get("icon_url"))
    hero_url = _validate_image_url("hero_url", payload.get("hero_url"))
    pool = await get_pool()
    async with pool.connection() as conn:
        if await series_db.slug_in_use(conn, slug):
            raise HTTPException(status_code=409, detail=f"Slug '{slug}' is already in use")
        row = await series_db.create_series(conn, name, slug, description, icon_url, hero_url)
    return dict(row)


@router.patch("/api/series/{series_id}")
async def update_series(series_id: int, payload: dict, _admin: dict = Depends(require_admin)):
    pool = await get_pool()
    async with pool.connection() as conn:
        current = await series_db.get_series_by_id(conn, series_id)
        if not current:
            raise HTTPException(status_code=404, detail="Series not found")
        updates: dict[str, object] = {}
        if "name" in payload:
            name = (payload.get("name") or "").strip()
            if not name:
                raise HTTPException(status_code=400, detail="name must not be empty")
            updates["name"] = name
        if "slug" in payload:
            slug = (payload.get("slug") or "").strip()
            if not _SLUG_RE.match(slug):
                raise HTTPException(status_code=400, detail="slug must be lowercase hyphenated (e.g. 'persona')")
            if slug != current["slug"] and await series_db.slug_in_use(conn, slug, exclude_id=series_id):
                raise HTTPException(status_code=409, detail=f"Slug '{slug}' is already in use")
            updates["slug"] = slug
        if "description" in payload:
            updates["description"] = (payload.get("description") or "").strip() or None
        if "icon_url" in payload:
            updates["icon_url"] = _validate_image_url("icon_url", payload.get("icon_url"))
        if "hero_url" in payload:
            updates["hero_url"] = _validate_image_url("hero_url", payload.get("hero_url"))
        if updates:
            row = await series_db.update_series(conn, series_id, updates)
        else:
            row = await series_db.get_series_by_id(conn, series_id)
    return dict(row)


@router.post("/api/series/{series_id}/games", status_code=201)
async def add_series_game(series_id: int, payload: dict, _admin: dict = Depends(require_admin)):
    game_id = payload.get("game_id")
    if not isinstance(game_id, int) or isinstance(game_id, bool):
        raise HTTPException(status_code=400, detail="game_id is required (int)")
    entry_types = _validate_entry_types(payload)
    order_index = _validate_order_index(payload)
    pool = await get_pool()
    async with pool.connection() as conn:
        if not await series_db.get_series_by_id(conn, series_id):
            raise HTTPException(status_code=404, detail="Series not found")
        if not await platform_game_exists(conn, game_id):
            raise HTTPException(status_code=404, detail="Game not found")
        if await series_db.membership_exists(conn, series_id, game_id):
            raise HTTPException(status_code=409, detail="Game is already in this series")
        if order_index is None:
            order_index = await series_db.next_order_index(conn, series_id)
        await series_db.insert_membership(conn, series_id, game_id, order_index, entry_types)
    return {"series_id": series_id, "game_id": game_id, "order_index": order_index, "entry_types": entry_types}


@router.post("/api/series/{series_id}/games/bulk", status_code=201)
async def add_series_games_bulk(series_id: int, payload: dict, _admin: dict = Depends(require_admin)):
    """Add many games at once; already-member games are skipped, not an error."""
    game_ids = payload.get("game_ids")
    if (
        not isinstance(game_ids, list)
        or not game_ids
        or any(not isinstance(g, int) or isinstance(g, bool) for g in game_ids)
    ):
        raise HTTPException(status_code=400, detail="game_ids must be a non-empty list of ints")
    entry_types = _validate_entry_types(payload)
    unique_ids = list(dict.fromkeys(game_ids))
    pool = await get_pool()
    async with pool.connection() as conn:
        if not await series_db.get_series_by_id(conn, series_id):
            raise HTTPException(status_code=404, detail="Series not found")
        for gid in unique_ids:
            if not await platform_game_exists(conn, gid):
                raise HTTPException(status_code=404, detail=f"Game {gid} not found")
        existing_set = await series_db.existing_member_ids(conn, series_id, unique_ids)
        added: list[int] = []
        skipped: list[int] = []
        order_index = await series_db.next_order_index(conn, series_id)
        for gid in unique_ids:
            if gid in existing_set:
                skipped.append(gid)
                continue
            await series_db.insert_membership(conn, series_id, gid, order_index, entry_types)
            order_index += 1
            added.append(gid)
    return {"added": added, "skipped": skipped}


@router.patch("/api/series/{series_id}/games/{game_id}")
async def update_series_game(series_id: int, game_id: int, payload: dict, _admin: dict = Depends(require_admin)):
    """Retag/reorder a membership. Changes cascade to the same-IGDB platform rows."""
    entry_types = _validate_entry_types(payload) if "entry_types" in payload else None
    order_index = _validate_order_index(payload) if "order_index" in payload else None
    pool = await get_pool()
    async with pool.connection() as conn:
        if not await series_db.membership_exists(conn, series_id, game_id):
            raise HTTPException(status_code=404, detail="Game is not in this series")
        if order_index is not None:
            await series_db.set_membership_order(conn, series_id, game_id, order_index)
        if entry_types is not None:
            await series_db.replace_membership_tags(conn, series_id, game_id, entry_types)
        membership = await series_db.get_membership(conn, series_id, game_id)
    return {
        "series_id": series_id,
        "game_id": game_id,
        "order_index": membership["order_index"],
        "entry_types": membership["entry_types"],
    }


@router.delete("/api/series/{series_id}/games/{game_id}", status_code=204)
async def remove_series_game(series_id: int, game_id: int, _admin: dict = Depends(require_admin)):
    pool = await get_pool()
    async with pool.connection() as conn:
        removed = await series_db.delete_membership_cascade(conn, series_id, game_id)
    if removed == 0:
        raise HTTPException(status_code=404, detail="Game is not in this series")
    return None
