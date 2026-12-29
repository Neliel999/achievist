"""Raw-response diagnostics for the Xbox 360 and Exophase scrapers.

Admin-only, read-only: each route dumps what the upstream API/HTML actually
returned, so a sync bug can be diagnosed from evidence instead of guessed at.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.deps import require_admin
from app.schemas.debug import ExophaseDebugResponse, Xbox360DebugResponse
from app.services import ServiceError
from app.services import debug as debug_service

router = APIRouter()


@router.get("/api/xbox-360-debug", response_model=Xbox360DebugResponse)
async def xbox_360_debug(game_id: int, xuid: str | None = None, *, admin: dict = Depends(require_admin)):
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
    XboxPlatform.external_id_for), so the right one can be looked up instead of assumed.
    Pass ?xuid= explicitly to check a specific account anyway (e.g. one that
    doesn't currently have a user_games row for this title).
    """
    try:
        return await debug_service.xbox_360_debug(game_id, xuid)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@router.get("/api/exophase-debug", response_model=ExophaseDebugResponse)
async def exophase_debug(admin: dict = Depends(require_admin)):
    """Debug Exophase integration: show games list fetch result and sample icon lookup."""
    try:
        return await debug_service.exophase_debug()
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)
