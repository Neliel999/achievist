"""Library services: the games page (deck building included), grouping and
guide-link refresh, and the Exophase Xbox-360 catalog import.

Like the other services, these own the pool and the orchestration and
return response-shaped dicts; the handlers in app/routers/games.py only
parse and delegate. DB access goes through the app.db modules, and the
Exophase scraper through the app.platforms.exophase module, so tests can
monkeypatch either where it is defined.
"""

from app import grouping, guide_links
from app.db import get_pool
from app.db.queries import games as games_db
from app.db.repositories import achievements as ach_db
from app.db.repositories import canonical as canonical_repo
from app.db.repositories import games as games_repo
from app.platforms import exophase
from app.services import ServiceError


# Columns that only exist to build decks; never part of the response.
_DECK_HELPER_KEYS = frozenset({"gkey", "g_pct", "g_earned", "g_play", "g_last", "g_hltb", "rn", "raw_name"})


def _clean_row(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in _DECK_HELPER_KEYS}


async def _build_decks(conn, user_id: int, rows: list[dict]) -> list[dict]:
    """Turn page rows into library items: a deck item for a grouped entry
    (aggregate + all member games), a plain game item otherwise (issue #176)."""
    gkeys = sorted({r["gkey"] for r in rows if r["gkey"] > 0})
    members: dict[int, list[dict]] = {}
    progress: dict[int, dict] = {}
    if gkeys:
        # Every member of the user's group, whatever the active filters are.
        member_rows = await games_db.get_deck_members(conn, user_id, gkeys)
        for m in member_rows:
            members.setdefault(m["gkey"], []).append(m)
        progress_rows = await games_db.get_deck_progress_rows(conn, user_id, gkeys)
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


async def get_games_page(
    user: dict, *, sort: str, platform: str | None, console: str | None,
    search: str | None, completion: str | None, page: int, page_size: int,
) -> dict:
    pool = await get_pool()
    async with pool.connection() as conn:
        total, rows = await games_db.get_games_page(
            conn, user["id"],
            sort=sort, platform=platform, console=console, search=search,
            completion=completion, page=page, page_size=page_size,
        )
        games = await _build_decks(conn, user["id"], rows)
    return {"total": total, "page": page, "page_size": page_size, "games": games}


async def import_exophase_catalog(platform_game_id: int, alt_title: str | None = None) -> dict:
    """
    Backfill the full locked+unlocked achievement catalog (with icons) for
    one Xbox 360 game, scraped directly from Exophase's public game page.

    Xbox's legacy v1 achievements API has no "list everything, locked or
    not" call, so native sync only ever creates a row for an achievement
    it's confirmed earned — a title can be stuck showing only a handful of
    achievements out of its real total until this runs. `alt_title` is tried
    after the game's own name when that doesn't match Exophase's listing for
    it (e.g. a name that differs slightly from Xbox's own).
    """
    pool = await get_pool()
    async with pool.connection() as conn:
        game = await games_repo.get_xbox_platform_game(conn, platform_game_id)
        if not game:
            raise ServiceError(404, "No xbox game with that id")

        existing = await games_repo.list_raw_achievement_names(conn, platform_game_id)
        existing_slugs = {exophase.to_slug(a["name"]) for a in existing}

        owner_ids = await games_repo.list_xbox_owner_ids(conn, platform_game_id)
        if not owner_ids:
            raise ServiceError(409, "No xbox account owns this game — nothing to attach imported rows to.")

    candidate_titles = [game["name"]] + ([alt_title] if alt_title else [])

    awards: list[dict] = []
    used_slug = None
    for title in candidate_titles:
        exo_slug = f"{exophase.to_slug(title)}-xbox-360"
        awards = await exophase.ExophaseService().fetch_game_page_awards(exo_slug)
        if awards:
            used_slug = exo_slug
            break

    if not awards:
        tried = ", ".join(f"{exophase.to_slug(t)}-xbox-360" for t in candidate_titles)
        raise ServiceError(
            404,
            f"No Exophase awards found for '{game['name']}' (tried: {tried}). "
            f"Check the game's exact title on exophase.com and retry with {{\"alt_title\": \"...\"}}.",
        )

    created = 0
    async with pool.connection() as conn:
        for award in awards:
            slug = exophase.to_slug(award["name"])
            if slug in existing_slugs:
                continue
            synth_id = f"exo-{slug}"
            ach_id = await ach_db.upsert_achievement(
                conn, platform_game_id, synth_id, award["name"],
                award.get("description"), award.get("icon"),
                exophase.to_int(award.get("points")), exophase.to_float(award.get("rarity_pct")),
            )
            for linked_id in owner_ids:
                await ach_db.upsert_user_achievement(conn, linked_id, ach_id, False, None)
            created += 1

    return {
        "game_name": game["name"], "exo_slug": used_slug,
        "awards_found": len(awards), "achievements_created": created,
    }


async def group_games(user_id: int, ids: list[int]) -> dict:
    """Link platform entries into one canonical game (one deck in the library)."""
    ids = sorted(set(ids))
    if len(ids) < 2:
        raise ServiceError(400, "select at least two games")
    pool = await get_pool()
    async with pool.connection() as conn:
        if await games_repo.owned_platform_game_ids(conn, user_id, ids) != set(ids):
            raise ServiceError(404, "game not found")
        target = await canonical_repo.group_games(conn, user_id, ids)
        await conn.commit()
    return {"canonical_game_id": target}


async def ungroup_games(user_id: int, ids: list[int]) -> dict:
    """Detach platform entries from their canonical game."""
    ids = sorted(set(ids))
    pool = await get_pool()
    async with pool.connection() as conn:
        if await games_repo.owned_platform_game_ids(conn, user_id, ids) != set(ids):
            raise ServiceError(404, "game not found")
        await canonical_repo.ungroup_games(conn, ids)
        await conn.commit()
    return {"ungrouped": len(ids)}


async def grouping_suggestions(user_id: int) -> dict:
    """Clusters of the user's platform entries that look like the same game."""
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await canonical_repo.get_grouping_suggestion_rows(conn, user_id)
        dismissed = await canonical_repo.list_dismissed_group_pairs(conn, user_id)
    by_id = {r["platform_game_id"]: r for r in rows}
    clusters = grouping.build_suggestions(
        [dict(r) for r in rows],
        {(d["pg_a"], d["pg_b"]) for d in dismissed},
    )
    return {"suggestions": [{"games": [by_id[i] for i in cluster]} for cluster in clusters]}


async def dismiss_grouping_suggestion(user_id: int, ids: list[int]) -> dict:
    """Remember, for this user, that these entries are not the same game."""
    ids = sorted(set(ids))
    pool = await get_pool()
    async with pool.connection() as conn:
        if await games_repo.owned_platform_game_ids(conn, user_id, ids) != set(ids):
            raise ServiceError(404, "game not found")
        pairs = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]
        if pairs:
            await canonical_repo.dismiss_group_pairs(conn, user_id, pairs)
        await conn.commit()
    return {"dismissed": len(pairs)}


async def refresh_guide_links(platform_game_id: int) -> dict:
    """Force an immediate re-scrape of a game's guide links."""
    pool = await get_pool()
    async with pool.connection() as conn:
        if not await games_repo.platform_game_exists(conn, platform_game_id):
            raise ServiceError(404, "Game not found")
        await ach_db.clear_guide_links(conn, platform_game_id)
        await guide_links.refresh_guide_links(platform_game_id)
        guide_url = await ach_db.get_platform_game_guide_url(conn, platform_game_id)
    return {"guide_url": guide_url}


async def game_detail(user_id: int, platform_game_id: int) -> dict:
    """One game's detail page: ownership-scoped row plus rarity and points."""
    pool = await get_pool()
    async with pool.connection() as conn:
        row = await games_db.get_game_detail(conn, user_id, platform_game_id)
        if not row:
            raise ServiceError(404, "Game not found")
        rarity_summary = await games_db.get_game_rarity_summary(
            conn, platform_game_id, row["linked_account_id"]
        )
        points_total = await games_db.get_game_points_total(
            conn, platform_game_id, row["linked_account_id"]
        )
    result = dict(row)
    result["rarity_summary"] = [dict(r) for r in rarity_summary]
    result["total_points"] = points_total
    return result


async def game_achievements(user_id: int, platform_game_id: int) -> list[dict]:
    """One game's achievements; the passive guide refresh is scheduled first."""
    pool = await get_pool()
    async with pool.connection() as conn:
        await guide_links.maybe_schedule_guide_refresh(conn, platform_game_id)
        rows = await games_db.list_game_achievements(conn, user_id, platform_game_id)
    return [dict(r) for r in rows]
