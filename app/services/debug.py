"""Diagnostics services behind the admin debug routes (app/routers/debug.py).

Each service gathers the raw evidence an admin needs to diagnose a scraper
from upstream responses plus the stored DB rows, and returns the dict the
route's response model validates. The routers only parse the request, call
one service and map ServiceError onto HTTP.
"""

from app import config
from app import http as http_mod
from app.db import get_pool
from app.db.queries import admin as admin_db
from app.platforms import exophase, xbox, xbox_auth
from app.services import ServiceError


def _sample(resp) -> object:
    """Parsed JSON for a 2xx response, raw text otherwise so errors stay visible."""
    return resp.json() if resp.status_code == 200 else resp.text


async def _other_titles_same_name(client, tokens, xuid: str, title_id: str, game_name: str) -> list[dict]:
    """Same-named titleIds besides `title_id` on this account's title history."""
    titlehub_resp = await client.get(
        f"{xbox.TITLEHUB}/users/xuid({xuid})/titles/titleHistory/decoration/Achievement",
        headers=xbox.xbl_headers(tokens),
    )
    if titlehub_resp.status_code != 200:
        return []
    others = []
    for t in titlehub_resp.json().get("titles") or []:
        if (t.get("name") or "").strip().lower() != game_name:
            continue
        if str(t.get("titleId")) == title_id:
            continue
        ach = t.get("achievement") or {}
        others.append({
            "titleId": t.get("titleId"),
            "currentAchievements": ach.get("currentAchievements"),
            "totalAchievements": ach.get("totalAchievements"),
        })
    return others


async def _check_account(client, tokens, owner: dict, title_id: str, game_name: str) -> dict:
    xuid = owner["xuid"]
    user_v1_resp = await client.get(
        f"{xbox.ACH}/users/xuid({xuid})/achievements",
        params={"titleId": title_id, "maxItems": 5},
        headers=xbox.xbl_headers(tokens, contract="1"),
    )
    user_v2_resp = await client.get(
        f"{xbox.ACH}/users/xuid({xuid})/achievements",
        params={"titleId": title_id, "maxItems": 5},
        headers=xbox.xbl_headers(tokens, contract="2"),
    )
    return {
        "xuid": xuid,
        "account": owner["display_name"] or owner["username"],
        "user_v1_status": user_v1_resp.status_code,
        "user_v1_sample": _sample(user_v1_resp),
        "user_v2_status": user_v2_resp.status_code,
        "user_v2_sample": _sample(user_v2_resp),
        "other_titleids_same_name": await _other_titles_same_name(
            client, tokens, xuid, title_id, game_name,
        ),
    }


async def xbox_360_debug(game_id: int, xuid: str | None = None) -> dict:
    """Raw contract v1/v2 achievement responses for a 360 game.

    Checks every account that owns the game unless ?xuid= names one; the
    per-owner titleHistory check also surfaces same-named titleIds whose
    achievements the sync's per-name dedup could be hiding.
    """
    pool = await get_pool()
    async with pool.connection() as conn:
        row = await admin_db.get_platform_game_title(conn, game_id)
        if not row:
            raise ServiceError(404, f"Game {game_id} not found")
        title_id = row["platform_app_id"]
        game_name = (row["name"] or "").strip().lower()

        owners = await admin_db.list_platform_game_owners(conn, game_id)

    refresh_token = config.XBOX_REFRESH_TOKEN or xbox_auth.load_refresh_token()
    if not refresh_token:
        raise ServiceError(400, "Xbox not configured")
    tokens = await xbox_auth.get_tokens(refresh_token)

    # Explicit ?xuid= wins; otherwise check every account that actually owns
    # this game (usually one, but nothing stops two family members owning
    # the same title under different Xbox accounts).
    targets = (
        [{"xuid": xuid, "display_name": None, "username": None}] if xuid
        else (owners or [{"xuid": tokens.xuid, "display_name": None, "username": "(signed-in account; no owner found)"}])
    )

    async with http_mod.make_client() as client:
        title_v1_resp = await client.get(
            f"{xbox.ACH}/titles/{title_id}/achievements",
            params={"maxItems": 5},
            headers=xbox.xbl_headers(tokens, contract="1"),
        )
        title_v2_resp = await client.get(
            f"{xbox.ACH}/titles/{title_id}/achievements",
            params={"maxItems": 5},
            headers=xbox.xbl_headers(tokens, contract="2"),
        )
        per_account = [
            await _check_account(client, tokens, owner, title_id, game_name)
            for owner in targets
        ]

    return {
        "game_id": game_id,
        "xbox_title_id": title_id,
        "signed_in_xuid": tokens.xuid,
        "title_v1_status": title_v1_resp.status_code,
        "title_v1_sample": _sample(title_v1_resp),
        "title_v2_status": title_v2_resp.status_code,
        "title_v2_sample": _sample(title_v2_resp),
        "accounts_checked": per_account,
    }


async def exophase_debug() -> dict:
    """Exophase games-list fetch result plus icon-match data for DB Xbox games."""
    if not config.EXOPHASE_PLAYER_ID:
        raise ServiceError(500, "EXOPHASE_PLAYER_ID not configured")

    access_token = config.EXOPHASE_ACCESS_TOKEN
    if not access_token:
        raise ServiceError(
            500,
            "EXOPHASE_ACCESS_TOKEN not set — copy the ACCESS_TOKEN cookie from your browser on exophase.com",
        )

    pool = await get_pool()
    async with http_mod.make_client() as client:
        try:
            exo_games = await exophase.ExophaseService(config.EXOPHASE_PLAYER_ID, access_token).fetch_games_list(client)
        except Exception as e:
            raise ServiceError(502, f"Games list fetch failed: {e}")

    xbox_360_games = [g for g in exo_games if g["is_360"]]
    all_games_slugs = {exophase.to_slug(g["title"]): g["master_id"] for g in exo_games}
    xbox_360_slugs = {exophase.to_slug(g["title"]): g["master_id"] for g in xbox_360_games}

    # Get Xbox games in our DB that have achievements with no icons
    async with pool.connection() as conn:
        db_rows = await admin_db.list_xbox_games_by_missing_icons(conn)

    match_results = []
    for row in db_rows:
        db_slug = exophase.to_slug(row["name"])
        exo_slug = exophase.match_title(row["name"])
        aliased = exo_slug != db_slug
        match_results.append({
            "db_game": row["name"],
            "slug": db_slug,
            "exo_slug": exo_slug if aliased else None,
            "missing_icons": row["missing_icons"],
            "exophase_match": all_games_slugs.get(exo_slug),
            "is_360_match": xbox_360_slugs.get(exo_slug),
        })

    return {
        "exophase_total_games": len(exo_games),
        "exophase_360_games": len(xbox_360_games),
        "exophase_360_titles": [g["title"] for g in xbox_360_games],
        "db_xbox_games_with_missing_icons": match_results,
    }
