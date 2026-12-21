"""Per-achievement guide-link lookup (TrueAchievements/TrueSteamAchievements).

Kept apart from app.main so router modules can schedule a refresh without
importing the application module (which imports the routers in turn).
"""

from app import jobs
from app.db import _fetchrow, get_pool
from app.db.achievements import (
    guide_links_need_refresh,
    has_unmatched_achievements,
    list_achievement_names,
    list_unmatched_achievement_names,
    mark_guide_links_fetched,
    set_achievement_guide_urls,
    set_platform_game_guide_url,
)
from app.http import HttpClientFactory
from app.platforms import trueachievements


async def _refresh_guide_links_via_search(conn, platform_game_id: int, game: dict, client_factory=None) -> None:
    """
    Look up exact achievement URLs via the Google Custom Search API instead
    of scraping TA/TSA directly — their site blocks server-side scraping
    (see app/platforms/trueachievements.py), but Google already has their
    pages indexed. Bounded to GUIDE_SEARCH_MAX_PER_REFRESH lookups per call
    to stay well under the free tier's daily quota; a game with more
    missing achievements than that just fills in gradually over multiple
    views, since matches are cached permanently (achievement URLs don't
    change) and this only ever looks up achievements still missing one.
    """
    achievements = await list_unmatched_achievement_names(
        conn, platform_game_id, trueachievements.GUIDE_SEARCH_MAX_PER_REFRESH,
    )
    mapping = {}
    for a in achievements:
        url = await trueachievements.search_achievement_url(game["platform"], game["name"], a["name"], client_factory=client_factory)
        if url:
            mapping[a["id"]] = url
    if mapping:
        await set_achievement_guide_urls(conn, mapping)


async def _refresh_guide_links(platform_game_id: int, client_factory=None) -> None:
    """
    Finds TrueSteamAchievements/TrueAchievements per-achievement links for
    this game and caches the result on the achievements themselves. Runs
    detached (jobs.spawn, same supervisor as the enrichment jobs
    in app/jobs.py) rather than blocking the request that triggered it — an external
    lookup is slow and best-effort by nature, so requests always serve
    whatever guide_url is already cached (possibly none, on a game's very
    first load) instead of waiting on it.
    """
    pool = await get_pool()
    async with pool.connection() as conn:
        game = await _fetchrow(conn, "SELECT platform, name FROM platform_games WHERE id = %s", platform_game_id)
        if not game:
            return

        if trueachievements.search_api_configured():
            await _refresh_guide_links_via_search(conn, platform_game_id, game, client_factory)
            return  # no 30-day gate for this path — see _maybe_schedule_guide_refresh

        # Fallback: the direct-scrape approach. TA/TSA's bot protection
        # blocks this in practice (see app/platforms/trueachievements.py's
        # docstring), so this mostly just confirms there's nothing to find —
        # kept as a cheap opportunistic attempt in case that ever changes,
        # and so an unconfigured deployment doesn't silently do nothing.
        links = await trueachievements.fetch_achievement_links(game["platform"], game["name"], client_factory=client_factory)
        if links:
            # A non-empty result means the guessed/overridden slug actually
            # resolved to a real achievements page — safe to cache as the
            # game-level fallback link too, unlike an unconfirmed guess.
            await set_platform_game_guide_url(
                conn, platform_game_id, trueachievements.game_url(game["platform"], game["name"]),
            )
            achievements = await list_achievement_names(conn, platform_game_id)
            mapping = {
                a["id"]: links[trueachievements.normalize_name(a["name"])]
                for a in achievements
                if trueachievements.normalize_name(a["name"]) in links
            }
            if mapping:
                await set_achievement_guide_urls(conn, mapping)
        await mark_guide_links_fetched(conn, platform_game_id)


async def _maybe_schedule_guide_refresh(conn, platform_game_id: int, client_factory: HttpClientFactory | None = None) -> None:
    if trueachievements.search_api_configured():
        # No 30-day gate here — only ever looks up achievements still
        # missing a link (bounded per call), so repeat views just
        # naturally taper off to zero work once everything's matched.
        if await has_unmatched_achievements(conn, platform_game_id):
            jobs.spawn(_refresh_guide_links(platform_game_id, client_factory), name=f"guide-links:{platform_game_id}")
    elif await guide_links_need_refresh(conn, platform_game_id):
        jobs.spawn(_refresh_guide_links(platform_game_id, client_factory), name=f"guide-links:{platform_game_id}")
