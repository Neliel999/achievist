"""Library routes: the game list, one game's detail/achievements, and grouping.

The static /api/games/* paths are declared before /api/games/{platform_game_id}
on purpose — Starlette matches in registration order, and the parameterized
route would otherwise swallow them (asserted in tests/test_route_inventory.py).
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app import grouping
from app.db import get_pool
from app.db.achievements import (
    clear_guide_links,
    get_platform_game_guide_url,
    search_achievements,
    upsert_achievement,
    upsert_user_achievement,
)
from app.db.canonical import (
    dismiss_group_pairs,
    get_grouping_suggestion_rows,
    group_games,
    list_dismissed_group_pairs,
    ungroup_games,
)
from app.db.games import (
    get_deck_members,
    get_deck_progress_rows,
    get_game_detail,
    get_game_points_total,
    get_game_rarity_summary,
    get_games_page,
    get_psn_consoles,
    get_xbox_platform_game,
    list_game_achievements,
    list_raw_achievement_names,
    list_xbox_owner_ids,
    owned_platform_game_ids,
    platform_game_exists,
)
from app.deps import get_client_factory, require_admin, require_user
from app.http import HttpClientFactory
from app.guide_links import _maybe_schedule_guide_refresh, _refresh_guide_links
from app.schemas.games import (
    AchievementSearchResponse,
    DismissGroupingResponse,
    GameAchievement,
    GameDetail,
    GamesResponse,
    GroupResponse,
    GroupingSuggestionsResponse,
    ImportExophaseCatalogResponse,
    PsnConsolesResponse,
    RefreshGuideLinksResponse,
    UngroupResponse,
)

router = APIRouter()


# Columns that only exist to build decks; never part of the response.
_DECK_HELPER_KEYS = frozenset({"gkey", "g_pct", "g_earned", "g_play", "g_last", "g_hltb", "rn", "raw_name"})


def _clean_row(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in _DECK_HELPER_KEYS}


def _games_page(total: int, page: int, page_size: int, games: list[dict]) -> dict:
    return {"total": total, "page": page, "page_size": page_size, "games": games}


async def _build_decks(conn, user_id: int, rows: list[dict]) -> list[dict]:
    """Turn page rows into library items: a deck item for a grouped entry
    (aggregate + all member games), a plain game item otherwise (issue #176)."""
    gkeys = sorted({r["gkey"] for r in rows if r["gkey"] > 0})
    members: dict[int, list[dict]] = {}
    progress: dict[int, dict] = {}
    if gkeys:
        # Every member of the user's group, whatever the active filters are.
        member_rows = await get_deck_members(conn, user_id, gkeys)
        for m in member_rows:
            members.setdefault(m["gkey"], []).append(m)
        progress_rows = await get_deck_progress_rows(conn, user_id, gkeys)
        progress = grouping.merge_progress([dict(r) for r in progress_rows])
    out = []
    for r in rows:
        ms = members.get(r["gkey"], [])
        if r["gkey"] > 0 and len(ms) >= 2:
            out.append({
                "type": "deck",
                "canonical_game_id": r["canonical_game_id"],
                "name": r["canonical_name"] or r["name"],
                "icon_url": r["icon_url"],
                "sgdb_cover_url": r["sgdb_cover_url"],
                # A member without its own cover inherits the first one found.
                "cover_url": next((m["sgdb_cover_url"] for m in ms if m["sgdb_cover_url"]), None),
                "playtime_minutes": r["g_play"],
                "completion_pct": r["g_pct"],
                "progress": progress.get(r["gkey"]),
                "members": [{**_clean_row(m), "type": "game"} for m in ms],
            })
        else:
            out.append({**_clean_row(r), "type": "game"})
    return out


@router.get("/api/games", response_model=GamesResponse)
async def games(
    sort: str = Query("recent", pattern="^(completion|recent|playtime|name|fastest)$"),
    platform: str | None = None,
    console: str | None = None,
    search: str | None = None,
    completion: str | None = Query(None, pattern="^(completed|in_progress|not_started)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    user: dict = Depends(require_user),
):
    pool = await get_pool()
    async with pool.connection() as conn:
        total, rows = await get_games_page(
            conn, user["id"],
            sort=sort, platform=platform, console=console, search=search,
            completion=completion, page=page, page_size=page_size,
        )
        return _games_page(total, page, page_size, await _build_decks(conn, user["id"], rows))


@router.get("/api/psn/consoles", response_model=PsnConsolesResponse)
async def psn_consoles(user: dict = Depends(require_user)):
    """Distinct individual PSN console tokens (PS5/PS4/PSVITA/PS3) across the user's games."""
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_psn_consoles(conn, user["id"])
    return {"consoles": [r["console"] for r in rows]}


@router.get("/api/achievements/search", response_model=AchievementSearchResponse)
async def achievements_search(
    q: str | None = None,
    rarity: str | None = Query(None, pattern="^(Legendary|Epic|Rare|Uncommon|Common)$"),
    platform: str | None = None,
    unlocked: str | None = Query(None, pattern="^(true|false)$"),
    sort: str = Query("rarity", pattern="^(rarity|name|points|unlocked_at)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=200),
    user: dict = Depends(require_user),
):
    """Search achievements across the whole library, not just within one game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        total, rows = await search_achievements(
            conn, user["id"],
            q=q, rarity=rarity, platform=platform, unlocked=unlocked,
            sort=sort, page=page, page_size=page_size,
        )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "achievements": [dict(r) for r in rows],
    }


@router.post("/api/games/group", response_model=GroupResponse)
async def group_games_endpoint(ids: list[int] = Query(...), _user: dict = Depends(require_user)):
    """Link platform entries into one canonical game (one deck in the library)."""
    ids = sorted(set(ids))
    if len(ids) < 2:
        raise HTTPException(status_code=400, detail="select at least two games")
    pool = await get_pool()
    async with pool.connection() as conn:
        if await owned_platform_game_ids(conn, _user["id"], ids) != set(ids):
            raise HTTPException(status_code=404, detail="game not found")
        target = await group_games(conn, _user["id"], ids)
        await conn.commit()
    return {"canonical_game_id": target}


@router.post("/api/games/ungroup", response_model=UngroupResponse)
async def ungroup_games_endpoint(ids: list[int] = Query(...), _user: dict = Depends(require_user)):
    """Detach platform entries from their canonical game."""
    ids = sorted(set(ids))
    pool = await get_pool()
    async with pool.connection() as conn:
        if await owned_platform_game_ids(conn, _user["id"], ids) != set(ids):
            raise HTTPException(status_code=404, detail="game not found")
        await ungroup_games(conn, ids)
        await conn.commit()
    return {"ungrouped": len(ids)}


@router.get("/api/games/grouping-suggestions", response_model=GroupingSuggestionsResponse)
async def grouping_suggestions(user: dict = Depends(require_user)):
    """Clusters of the user's platform entries that look like the same game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await get_grouping_suggestion_rows(conn, user["id"])
        dismissed = await list_dismissed_group_pairs(conn, user["id"])
    by_id = {r["platform_game_id"]: r for r in rows}
    clusters = grouping.build_suggestions(
        [dict(r) for r in rows],
        {(d["pg_a"], d["pg_b"]) for d in dismissed},
    )
    return {"suggestions": [{"games": [by_id[i] for i in cluster]} for cluster in clusters]}


@router.post("/api/games/grouping-suggestions/dismiss", response_model=DismissGroupingResponse)
async def dismiss_grouping_suggestion(ids: list[int] = Query(...), _user: dict = Depends(require_user)):
    """Remember, for this user, that these entries are not the same game."""
    ids = sorted(set(ids))
    pool = await get_pool()
    async with pool.connection() as conn:
        if await owned_platform_game_ids(conn, _user["id"], ids) != set(ids):
            raise HTTPException(status_code=404, detail="game not found")
        pairs = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]
        if pairs:
            await dismiss_group_pairs(conn, _user["id"], pairs)
        await conn.commit()
    return {"dismissed": len(pairs)}


@router.get("/api/games/{platform_game_id}", response_model=GameDetail)
async def game_detail(platform_game_id: int, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        row = await get_game_detail(conn, user["id"], platform_game_id)
        if not row:
            raise HTTPException(status_code=404, detail="Game not found")
        rarity_summary = await get_game_rarity_summary(conn, platform_game_id, row["linked_account_id"])
        points_total = await get_game_points_total(conn, platform_game_id, row["linked_account_id"])
    if not row:
        raise HTTPException(status_code=404, detail="Game not found")
    result = dict(row)
    result["rarity_summary"] = [dict(r) for r in rarity_summary]
    result["total_points"] = points_total
    return result


@router.post("/api/games/{platform_game_id}/refresh-guide-links", response_model=RefreshGuideLinksResponse)
async def refresh_guide_links(platform_game_id: int, user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """
    Force an immediate re-scrape, bypassing the 30-day cache — for when a
    slug override/fix ships after a game was already marked checked (see
    clear_guide_links), or the site's page has visibly changed. Runs
    synchronously (unlike the passive on-view scrape) since this is an
    explicit user action expecting a result.
    """
    pool = await get_pool()
    async with pool.connection() as conn:
        if not await platform_game_exists(conn, platform_game_id):
            raise HTTPException(status_code=404, detail="Game not found")
        await clear_guide_links(conn, platform_game_id)
        await _refresh_guide_links(platform_game_id, client_factory)
        guide_url = await get_platform_game_guide_url(conn, platform_game_id)
    return {"guide_url": guide_url}


@router.get("/api/games/{platform_game_id}/achievements", response_model=list[GameAchievement])
async def game_achievements(platform_game_id: int, user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    pool = await get_pool()
    async with pool.connection() as conn:
        await _maybe_schedule_guide_refresh(conn, platform_game_id, client_factory)
        rows = await list_game_achievements(conn, user["id"], platform_game_id)
    return [dict(r) for r in rows]


@router.post("/api/games/{platform_game_id}/import-exophase-catalog", response_model=ImportExophaseCatalogResponse)
async def import_exophase_catalog(
    platform_game_id: int, payload: dict | None = None, admin: dict = Depends(require_admin),
    client_factory: HttpClientFactory = Depends(get_client_factory),
):
    """
    Backfill the full locked+unlocked achievement catalog (with icons) for
    one Xbox 360 game, scraped directly from Exophase's public game page.

    Xbox's legacy v1 achievements API has no "list everything, locked or
    not" call, so native sync only ever creates a row for an achievement
    it's confirmed earned — a title can be stuck showing only a handful of
    achievements out of its real total until this runs. Optional body
    {"alt_title": str} — the game's own name is tried first; pass this if
    that doesn't match Exophase's listing for it (e.g. a name that differs
    slightly from Xbox's own).
    """
    from app.platforms.exophase import ExophaseService, _to_slug, _to_int, _to_float

    pool = await get_pool()
    async with pool.connection() as conn:
        game = await get_xbox_platform_game(conn, platform_game_id)
        if not game:
            raise HTTPException(status_code=404, detail="No xbox game with that id")

        existing = await list_raw_achievement_names(conn, platform_game_id)
        existing_slugs = {_to_slug(a["name"]) for a in existing}

        owner_ids = await list_xbox_owner_ids(conn, platform_game_id)
        if not owner_ids:
            raise HTTPException(status_code=409, detail="No xbox account owns this game — nothing to attach imported rows to.")

    alt_title = (payload or {}).get("alt_title")
    candidate_titles = [game["name"]] + ([alt_title] if alt_title else [])

    awards: list[dict] = []
    used_slug = None
    for title in candidate_titles:
        exo_slug = f"{_to_slug(title)}-xbox-360"
        awards = await ExophaseService(client_factory).fetch_game_page_awards(exo_slug)
        if awards:
            used_slug = exo_slug
            break

    if not awards:
        tried = ", ".join(f"{_to_slug(t)}-xbox-360" for t in candidate_titles)
        raise HTTPException(
            status_code=404,
            detail=f"No Exophase awards found for '{game['name']}' (tried: {tried}). "
                   f"Check the game's exact title on exophase.com and retry with {{\"alt_title\": \"...\"}}.",
        )

    created = 0
    async with pool.connection() as conn:
        for award in awards:
            slug = _to_slug(award["name"])
            if slug in existing_slugs:
                continue
            synth_id = f"exo-{slug}"
            ach_id = await upsert_achievement(
                conn, platform_game_id, synth_id, award["name"],
                award.get("description"), award.get("icon"),
                _to_int(award.get("points")), _to_float(award.get("rarity_pct")),
            )
            for linked_id in owner_ids:
                await upsert_user_achievement(conn, linked_id, ach_id, False, None)
            created += 1

    return {
        "game_name": game["name"], "exo_slug": used_slug,
        "awards_found": len(awards), "achievements_created": created,
    }
