"""Raw-response diagnostics for the Xbox 360 and Exophase scrapers.

Admin-only, read-only: each route dumps what the upstream API/HTML actually
returned, so a sync bug can be diagnosed from evidence instead of guessed at.
"""

from fastapi import APIRouter, Depends, HTTPException

from app import config
from app.db import get_pool
from app.db.admin import (
    get_platform_game_title,
    list_platform_game_owners,
    list_xbox_games_by_missing_icons,
)
from app.deps import get_client_factory, require_admin
from app.http import HttpClientFactory
from app.schemas.debug import ExophaseDebugResponse, Xbox360DebugResponse

router = APIRouter()


@router.get("/api/xbox-360-debug", response_model=Xbox360DebugResponse)
async def xbox_360_debug(game_id: int, xuid: str | None = None, *, admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """
    Return raw contract v1/v2 achievement API responses for a 360 game (use
    the Achievist game_id from /game/<id> URL).

    Always querying tokens.xuid (the backend's signed-in account) used to be
    a real trap here: "one backend Xbox sign-in authorizes all lookups, then
    individual accounts get added by gamertag" means the game's actual owner
    can easily be a *different* xuid than the signed-in one. Querying the
    wrong xuid returns a perfectly well-formed 200 with an empty achievement
    list — indistinguishable from "this account genuinely has nothing here"
    unless you know to doubt it. linked_accounts.external_id *is* the xuid
    for xbox (every account is keyed by xuid, gamertag or not — see
    XboxPlatform.sync), so the right one can be looked up instead of assumed.
    Pass ?xuid= explicitly to check a specific account anyway (e.g. one that
    doesn't currently have a user_games row for this title).
    """
    from app.xbox_auth import get_tokens, load_refresh_token
    from app.platforms.xbox import _xbl_headers, _ACH, _TITLEHUB
    pool = await get_pool()
    async with pool.connection() as conn:
        row = await get_platform_game_title(conn, game_id)
        if not row:
            raise HTTPException(status_code=404, detail=f"Game {game_id} not found")
        title_id = row["platform_app_id"]
        game_name = (row["name"] or "").strip().lower()

        owners = await list_platform_game_owners(conn, game_id)

    refresh_token = config.XBOX_REFRESH_TOKEN or load_refresh_token()
    if not refresh_token:
        raise HTTPException(status_code=400, detail="Xbox not configured")
    tokens = await get_tokens(refresh_token, client_factory)

    # Explicit ?xuid= wins; otherwise check every account that actually owns
    # this game (usually one, but nothing stops two family members owning
    # the same title under different Xbox accounts).
    targets = (
        [{"xuid": xuid, "display_name": None, "username": None}] if xuid
        else (owners or [{"xuid": tokens.xuid, "display_name": None, "username": "(signed-in account; no owner found)"}])
    )

    async with client_factory.create() as client:
        title_v1_resp = await client.get(
            f"{_ACH}/titles/{title_id}/achievements",
            params={"maxItems": 5},
            headers=_xbl_headers(tokens, contract="1"),
        )
        title_v2_resp = await client.get(
            f"{_ACH}/titles/{title_id}/achievements",
            params={"maxItems": 5},
            headers=_xbl_headers(tokens, contract="2"),
        )

        per_account = []
        for owner in targets:
            user_v1_resp = await client.get(
                f"{_ACH}/users/xuid({owner['xuid']})/achievements",
                params={"titleId": title_id, "maxItems": 5},
                headers=_xbl_headers(tokens, contract="1"),
            )
            user_v2_resp = await client.get(
                f"{_ACH}/users/xuid({owner['xuid']})/achievements",
                params={"titleId": title_id, "maxItems": 5},
                headers=_xbl_headers(tokens, contract="2"),
            )

            # The sync path deliberately keeps only one Xbox titleId per game
            # *name* (titleHistory can list a console release and a separate
            # re-listing — e.g. a backward-compatibility relist — as two
            # different titleIds for what is visibly the same game), to
            # avoid showing duplicate rows. That collapsing only decides
            # which titleId's achievements get *fetched* — it never merges
            # the two — so if real unlocks are split across both titleIds,
            # whichever one loses the "best" comparison is invisible to the
            # app forever, not just this sync. Surfacing every titleId under
            # this name here is how to tell whether that's actually happening
            # rather than guessing at a second sync-logic fix blind.
            other_titles = []
            titlehub_resp = await client.get(
                f"{_TITLEHUB}/users/xuid({owner['xuid']})/titles/titleHistory/decoration/Achievement",
                headers=_xbl_headers(tokens),
            )
            if titlehub_resp.status_code == 200:
                for t in titlehub_resp.json().get("titles") or []:
                    if (t.get("name") or "").strip().lower() != game_name:
                        continue
                    if str(t.get("titleId")) == title_id:
                        continue
                    ach = t.get("achievement") or {}
                    other_titles.append({
                        "titleId": t.get("titleId"),
                        "currentAchievements": ach.get("currentAchievements"),
                        "totalAchievements": ach.get("totalAchievements"),
                    })

            per_account.append({
                "xuid": owner["xuid"],
                "account": owner["display_name"] or owner["username"],
                "user_v1_status": user_v1_resp.status_code,
                "user_v1_sample": user_v1_resp.json() if user_v1_resp.status_code == 200 else user_v1_resp.text,
                "user_v2_status": user_v2_resp.status_code,
                "user_v2_sample": user_v2_resp.json() if user_v2_resp.status_code == 200 else user_v2_resp.text,
                # Non-empty here means real achievements are likely split
                # across two titleIds for this game and the sync's per-name
                # "keep the best one" dedup is hiding the other set.
                "other_titleids_same_name": other_titles,
            })

    return {
        "game_id": game_id,
        "xbox_title_id": title_id,
        "signed_in_xuid": tokens.xuid,
        "title_v1_status": title_v1_resp.status_code,
        "title_v1_sample": title_v1_resp.json() if title_v1_resp.status_code == 200 else title_v1_resp.text,
        "title_v2_status": title_v2_resp.status_code,
        "title_v2_sample": title_v2_resp.json() if title_v2_resp.status_code == 200 else title_v2_resp.text,
        "accounts_checked": per_account,
    }


@router.get("/api/exophase-debug", response_model=ExophaseDebugResponse)
async def exophase_debug(admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """Debug Exophase integration: show games list fetch result and sample icon lookup."""
    from app.platforms.exophase import (
        _EXOPHASE_TITLE_ALIASES,
        _to_slug,
        ExophaseService,
    )

    if not config.EXOPHASE_PLAYER_ID:
        raise HTTPException(status_code=500, detail="EXOPHASE_PLAYER_ID not configured")

    access_token = config.EXOPHASE_ACCESS_TOKEN
    if not access_token:
        raise HTTPException(status_code=500, detail="EXOPHASE_ACCESS_TOKEN not set — copy the ACCESS_TOKEN cookie from your browser on exophase.com")

    pool = await get_pool()
    exo = ExophaseService(client_factory)
    try:
        exo_games = await exo.fetch_games_list(config.EXOPHASE_PLAYER_ID, access_token)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Games list fetch failed: {e}")

    xbox_360_games = [g for g in exo_games if g["is_360"]]
    all_games_slugs = {_to_slug(g["title"]): g["master_id"] for g in exo_games}
    xbox_360_slugs = {_to_slug(g["title"]): g["master_id"] for g in xbox_360_games}

    # Get Xbox games in our DB that have achievements with no icons
    async with pool.connection() as conn:
        db_rows = await list_xbox_games_by_missing_icons(conn)

    match_results = []
    for row in db_rows:
        db_slug = _to_slug(row["name"])
        exo_slug = _EXOPHASE_TITLE_ALIASES.get(db_slug, db_slug)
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
