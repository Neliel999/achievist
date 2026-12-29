"""
GOG platform sync — direct against GOG's API, no Exophase middleman.

Auth is per-user OAuth via app/platforms/gog_auth.py (stored on the linked account as a
refresh token; external_id is the numeric GOG user id from the token response).

Pipeline per sync:
1. GET https://embed.gog.com/user/data/games        → owned product ids
2. per product: resolve the per-game Galaxy client id from gogdb.org build data
   (product.json → latest listed build → builds/<id>.json → clientId), cached
   in platform_games.gog_client_id. The per-game client *secret* in the same
   build data is only needed for writes; reads use the user token.
3. GET https://gameplay.gog.com/clients/{clientId}/users/{userId}/achievements
   → full achievement catalog incl. locked items, unlock dates, icons, rarity.
4. GET https://www.gog.com/u/<username>/games/stats → public-profile gameplay
   stats (HAL JSON, 50/page; username from embed.gog.com/userData.json).
   game.id is the GOG product id, so playtime joins straight onto app_id.
   Only serves data when the profile exposes game stats; otherwise playtime
   stays 0 (the UI hides a 0 playtime badge).

Unofficial endpoints throughout — every external call degrades gracefully:
non-200s are logged and skip that product/lookup instead of failing the run.
Respects config.REQUEST_DELAY_SECONDS between external calls.

Reference: https://github.com/timendum/gog-achievements-gui (src/bun/gog/)
"""

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

import httpx

from app import config
from app.http import make_client
from app.platforms import gog_auth
from app.platforms.base import (
    KnownSyncState,
    Platform,
    ProgressReporter,
    SyncedAchievement,
    SyncedGame,
    SyncResult,
)

log = logging.getLogger(__name__)

_EMBED = "https://embed.gog.com"
_GAMEPLAY = "https://gameplay.gog.com"
_GOGDB = "https://www.gogdb.org"
_PROFILE = "https://www.gog.com"
_MAX_STATS_PAGES = 100  # 50 items/page → 5000-game cap; ample for a GOG library

_GAMEPLAY_HEADERS = {"Accept": "application/json", "X-Gog-Lc": "en"}

_TS_SUFFIX_RE = re.compile(r"([+-]\d{2})(\d{2})$")


def _parse_unlock_time(value) -> datetime | None:
    """GOG date_unlocked, e.g. '2024-01-02T15:04:05+0000' or ISO with Z."""
    if not value:
        return None
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    s = _TS_SUFFIX_RE.sub(r"\1:\2", s)  # '+0000' → '+00:00'
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _to_float(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


async def fetch_owned_product_ids(client: httpx.AsyncClient, access_token: str) -> list[int]:
    """Owned GOG product ids (includes DLC ids; achievement-less products are skipped later)."""
    resp = await client.get(
        f"{_EMBED}/user/data/games",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"GOG library request failed ({resp.status_code})")
    owned = resp.json().get("owned") or []
    return [int(p) for p in owned]


async def fetch_product_info(client: httpx.AsyncClient, product_id: int) -> dict | None:
    """
    gogdb.org product.json → {"client_id", "title", "cover"} from the latest
    listed build's build data. Returns None on any failure (404 for non-game
    products, missing builds, network errors) — callers skip the product.
    """
    resp = await client.get(f"{_GOGDB}/data/products/{product_id}/product.json")
    if resp.status_code != 200:
        return None
    product = resp.json()
    builds = [b for b in product.get("builds") or [] if b.get("date_published") and b.get("listed")]
    if not builds:
        return None
    builds.sort(key=lambda b: b["date_published"], reverse=True)
    build_id = builds[0]["id"]
    await asyncio.sleep(config.REQUEST_DELAY_SECONDS)
    build_resp = await client.get(f"{_GOGDB}/data/products/{product_id}/builds/{build_id}.json")
    if build_resp.status_code != 200:
        return None
    client_id = build_resp.json().get("clientId")
    if not client_id:
        return None
    cover = product.get("image_boxart") or product.get("image_background") or ""
    if cover.startswith("//"):
        cover = "https:" + cover
    return {
        "client_id": str(client_id),
        "title": product.get("title") or str(product_id),
        "cover": cover or None,
    }


async def fetch_achievements(
    client: httpx.AsyncClient, client_id: str, user_id: str, access_token: str,
) -> list[dict]:
    """Full achievement catalog for one game (locked + unlocked). [] on non-200."""
    resp = await client.get(
        f"{_GAMEPLAY}/clients/{client_id}/users/{user_id}/achievements",
        headers={**_GAMEPLAY_HEADERS, "Authorization": f"Bearer {access_token}"},
    )
    if resp.status_code != 200:
        log.warning("GOG achievements request failed for client %s (%s)", client_id, resp.status_code)
        return []
    return resp.json().get("items") or []


async def fetch_profile_game_stats(client: httpx.AsyncClient, username: str) -> dict[str, dict]:
    """
    Public profile gameplay stats: GET www.gog.com/u/<username>/games/stats
    (HAL JSON, 50 items/page, no auth needed) →
    {product_id: {"playtime_minutes": int, "last_played": datetime | None}}.
    playtime is minutes; lastSession is ISO-8601. Games without reported
    sessions are simply absent. Empty dict when the profile hides game stats
    or the request fails — those games keep playtime 0. Read-only.
    """
    stats: dict[str, dict] = {}
    for page in range(1, _MAX_STATS_PAGES + 1):
        resp = await client.get(
            f"{_PROFILE}/u/{username}/games/stats",
            params={"page": page, "sort": "playtime", "order": "desc"},
        )
        if resp.status_code != 200:
            if page == 1:
                log.warning(
                    "GOG profile gameplay stats unavailable for %r (%s) — playtime stays 0",
                    username, resp.status_code,
                )
            break
        data = resp.json()
        for item in (data.get("_embedded") or {}).get("items") or []:
            product_id = str((item.get("game") or {}).get("id") or "")
            if not product_id:
                continue
            for entry in (item.get("stats") or {}).values():
                playtime = entry.get("playtime")
                if playtime is None:
                    continue
                stats[product_id] = {
                    "playtime_minutes": max(0, int(playtime)),
                    "last_played": _parse_unlock_time(entry.get("lastSession")),
                }
        if page >= int(data.get("pages") or 1):
            break
        await asyncio.sleep(config.REQUEST_DELAY_SECONDS)
    return stats


@dataclass
class GOGKnownState(KnownSyncState):
    # {app_id: {gog_client_id, name, icon_url}} for this account's stored
    # gog platform_games — lets the fetch skip the gogdb round-trips it already
    # did.
    gog_catalog: dict[str, dict] = field(default_factory=dict)


class GOGPlatform(Platform):
    KEY = "gog"
    LABEL = "GOG"
    # Credentials come from the OAuth "Sign in with GOG" flow (app/platforms/gog_auth.py)
    # and live in the account's credentials JSON — there are no form fields.
    # external_id is the numeric GOG user id from the token response.
    AUTH_TYPE = "oauth"
    CONNECT_FIELDS = []
    SECRET_CRED_KEYS = {"refresh_token", "access_token"}
    # One account per platform per user: drop the stale fixed-id "gog" row left
    # by the old Exophase-based connect; repair pre-Exophase gog rows.
    SYNC_MAINTENANCE = ("replace_other_accounts", "repair_legacy_gog_rows")
    KNOWN_STATE = GOGKnownState

    async def fetch(self, account: dict, known: GOGKnownState,
                    progress: ProgressReporter) -> SyncResult:
        credentials = account.get("credentials") or {}
        access_token, new_credentials = await gog_auth.get_access_token(credentials)
        user_id = str(account["external_id"])
        result = SyncResult(
            games=[],
            credentials=new_credentials if new_credentials != credentials else None,
        )

        delay = config.REQUEST_DELAY_SECONDS
        async with make_client() as client:
            owned = await fetch_owned_product_ids(client, access_token)
            log.info("gog: %d owned products", len(owned))
            user_data = await gog_auth.fetch_user_data(access_token)
            username = str(user_data.get("username") or "")
            playtime_by_product: dict[str, dict] = {}
            if username:
                await asyncio.sleep(delay)
                playtime_by_product = await fetch_profile_game_stats(client, username)
                log.info("gog: %d products with profile playtime", len(playtime_by_product))
            else:
                log.warning("gog: no username from userData.json — playtime stays 0")

            for product_id in owned:
                app_id = str(product_id)
                progress.inc("games_seen")

                row = known.gog_catalog.get(app_id)
                if row and row.get("gog_client_id"):
                    client_id, title, cover = row["gog_client_id"], row["name"], row["icon_url"]
                else:
                    await asyncio.sleep(delay)
                    info = await fetch_product_info(client, product_id)
                    if not info:
                        continue  # not a game / no usable build — skip
                    client_id, title, cover = info["client_id"], info["title"], info["cover"]

                await asyncio.sleep(delay)
                items = await fetch_achievements(client, client_id, user_id, access_token)
                total = len(items)
                if not total:
                    continue  # DLCs/extras without achievements

                unlock_times = [t for t in (_parse_unlock_time(it.get("date_unlocked")) for it in items) if t]
                earned = len(unlock_times)
                profile = playtime_by_product.get(app_id) or {}
                minutes = profile.get("playtime_minutes") or 0
                last_played = profile.get("last_played") or (max(unlock_times) if unlock_times else None)

                achievements = []
                for it in items:
                    ach_id = str(it.get("achievement_id") or it.get("achievement_key") or "")
                    if not ach_id:
                        continue
                    progress.inc("achievements_synced")
                    unlocked = bool(it.get("date_unlocked"))
                    icon = it.get("image_url_unlocked") if unlocked else it.get("image_url_locked")
                    achievements.append(SyncedAchievement(
                        platform_ach_id=ach_id,
                        name=it.get("name") or ach_id,
                        description=it.get("description"),
                        icon_url=icon,
                        rarity_pct=_to_float(it.get("rarity")),
                        unlocked=unlocked,
                        unlocked_at=_parse_unlock_time(it.get("date_unlocked")),
                    ))

                result.games.append(SyncedGame(
                    platform_app_id=app_id,
                    name=title,
                    icon_url=cover,
                    total_achievements=total,
                    earned=earned,
                    playtime_minutes=minutes,
                    last_played_at=last_played,
                    gog_client_id=client_id,
                    achievements=achievements,
                ))

        return result
