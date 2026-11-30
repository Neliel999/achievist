"""Series routes: editorial groupings of games (e.g. "Persona"), curated manually.

Reads are for any logged-in user, writes are admin-only. The queries live in
app/db/series.py; the static /api/series collection route is declared before
/api/series/{slug} (asserted in tests/test_route_inventory.py).
"""

import re

from fastapi import APIRouter, Depends, HTTPException

from app.db import get_pool
from app.db import series as series_db
from app.db.games import platform_game_exists
from app.deps import require_admin, require_user

router = APIRouter()

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "series"


def _validate_icon_url(url) -> str | None:
    url = (url or "").strip() or None
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="icon_url must be an http(s) URL or empty")
    return url


@router.get("/api/series")
async def list_series(user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        return await series_db.list_series(conn, user["id"])


@router.get("/api/series/{slug}")
async def series_detail(slug: str, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        series = await series_db.get_series_by_slug(conn, slug)
        if not series:
            raise HTTPException(status_code=404, detail="Series not found")
        agg = await series_db.series_aggregate(conn, user["id"], series["id"])
        games = await series_db.series_game_rows(conn, user["id"], series["id"])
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
    icon_url = _validate_icon_url(payload.get("icon_url"))
    pool = await get_pool()
    async with pool.connection() as conn:
        if await series_db.slug_in_use(conn, slug):
            raise HTTPException(status_code=409, detail=f"Slug '{slug}' is already in use")
        row = await series_db.create_series(conn, name, slug, description, icon_url)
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
            updates["icon_url"] = _validate_icon_url(payload.get("icon_url"))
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
    entry_type = payload.get("entry_type") or "main"
    if entry_type not in series_db.SERIES_ENTRY_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"entry_type must be one of: {', '.join(series_db.SERIES_ENTRY_TYPES)}",
        )
    order_index = payload.get("order_index")
    if order_index is not None and (not isinstance(order_index, int) or isinstance(order_index, bool)):
        raise HTTPException(status_code=400, detail="order_index must be an int")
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
        row = await series_db.insert_membership(conn, series_id, game_id, order_index, entry_type)
    return dict(row)


@router.delete("/api/series/{series_id}/games/{game_id}", status_code=204)
async def remove_series_game(series_id: int, game_id: int, _admin: dict = Depends(require_admin)):
    pool = await get_pool()
    async with pool.connection() as conn:
        removed = await series_db.delete_membership_cascade(conn, series_id, game_id)
    if removed == 0:
        raise HTTPException(status_code=404, detail="Game is not in this series")
    return None
