"""Platform and connected-account routes: schemas, linking, service sign-in.

The static /api/platforms and /api/accounts routes are declared before
/api/accounts/{account_id} on purpose — Starlette matches in registration
order, and the parameterized route would otherwise swallow them (asserted in
tests/test_route_inventory.py).
"""

from fastapi import APIRouter, Depends, HTTPException

from app import config
from app.db import get_pool
from app.db.repositories.accounts import (
    delete_account,
    get_account,
    list_accounts as db_list_accounts,
)
from app.deps import get_sync_service, require_admin, require_user
from app.platforms import PLATFORMS
from app.sync import SyncService
from app.schemas.accounts import (
    Account,
    ConnectAccountResponse,
    PlatformSchema,
    PsnServiceTicketResponse,
    ServiceStatus,
    XboxDedupGamesResponse,
    XboxDedupResponse,
)
from app.schemas.common import SyncTriggerResponse
from app.services import ServiceError
from app.services import accounts as accounts_service

router = APIRouter()


# ── Connected-account management ─────────────────────────────────────────────


def _redact_account(row: dict) -> dict:
    """Serialize an account for the UI, masking secret credential values."""
    platform_cls = PLATFORMS.get(row["platform"])
    secret_fields = set()
    if platform_cls:
        secret_fields = {f["name"] for f in platform_cls.CONNECT_FIELDS if f.get("secret")}
        secret_fields |= set(getattr(platform_cls, "SECRET_CRED_KEYS", ()))
    creds = row.get("credentials") or {}
    safe_creds = {
        k: ("••••••" if k in secret_fields and v else v)
        for k, v in creds.items()
    }
    return {
        "id": row["id"],
        "platform": row["platform"],
        "external_id": row["external_id"],
        "display_name": row["display_name"],
        "enabled": row["enabled"],
        "status": row.get("status"),
        "last_error": row.get("last_error"),
        "last_synced_at": row.get("last_synced_at"),
        "credentials": safe_creds,
    }


@router.get(
    "/api/platforms",
    response_model=list[PlatformSchema],
    # CONNECT_FIELDS entries only carry the keys each platform sets
    response_model_exclude_unset=True,
)
async def list_platforms(_user: dict = Depends(require_user)):
    """Connection schemas for every supported platform (drives the Settings UI)."""
    return [cls.connect_schema() for cls in PLATFORMS.values()]


@router.get("/api/accounts", response_model=list[Account])
async def list_accounts(user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await db_list_accounts(conn, user["id"])
    return [_redact_account(r) for r in rows]


@router.post("/api/accounts", status_code=201, response_model=ConnectAccountResponse)
async def connect_account(payload: dict, user: dict = Depends(require_user)):
    """
    Connect (or update) an account for the logged-in user.
    Body: {"platform": "steam", "external_id": "...", "credentials": {...}}
    For fixed-identity platforms (gw2, xbox, ubisoft) external_id is optional.
    """
    try:
        return await accounts_service.connect_account(payload, user)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e


@router.delete("/api/accounts/{account_id}", status_code=204)
async def disconnect_account(account_id: int, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        acct = await get_account(conn, account_id, user["id"])
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        await delete_account(conn, account_id, user["id"])
    return None


@router.post("/api/accounts/{account_id}/sync", status_code=202, response_model=SyncTriggerResponse)
async def sync_account(
    account_id: int,
    user: dict = Depends(require_user),
    sync_service: SyncService = Depends(get_sync_service),
):
    try:
        return await accounts_service.sync_account(sync_service, account_id, user["id"])
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e


@router.post(
    "/api/xbox-dedup",
    response_model=XboxDedupResponse,
    # the no-duplicates branch omits kept_games — don't emit it as null
    response_model_exclude_unset=True,
)
async def xbox_dedup(user: dict = Depends(require_user)):
    """
    Consolidate this user's duplicate Xbox accounts: keep the linked account
    with the most stored games and delete the others (removes duplicate
    library entries).
    """
    try:
        return await accounts_service.xbox_dedup(user["id"])
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e


@router.post("/api/xbox-dedup-games", response_model=XboxDedupGamesResponse)
async def xbox_dedup_games(admin: dict = Depends(require_admin)):
    """
    Merge duplicate Xbox games: Xbox's titleHistory returns a separate titleId
    per platform release of the same game (e.g. console vs PC/Game Pass), which
    show up as visual duplicates. For each set of platform_games sharing the
    same (lowercased) name, keep the one with the most achievements earned and
    delete the rest.
    """
    try:
        return await accounts_service.xbox_dedup_games()
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e


@router.get("/api/psn-service-status", response_model=ServiceStatus)
async def psn_service_status(_user: dict = Depends(require_user)):
    """Whether the backend PlayStation session is present and still valid."""
    from app.platforms.psn_auth import service_ticket_valid
    return {"signed_in": await service_ticket_valid()}


@router.post("/api/psn-service-ticket", response_model=PsnServiceTicketResponse)
async def psn_service_ticket(payload: dict, admin: dict = Depends(require_admin)):
    """
    Store the backend PlayStation credential from an npsso token.
    Body: {"npsso": "<64-char token from ca.account.sony.com/api/v1/ssocookie>"}

    Admin-only: this overwrites the install-wide PSN refresh token file in
    config.DATA_DIR that every account's PSN sync reads, so any signed-in
    family member could otherwise re-point the household's PlayStation
    sign-in at their account.
    """
    try:
        return await accounts_service.psn_service_ticket(payload.get("npsso"))
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e


@router.get("/api/xbox-service-status", response_model=ServiceStatus)
async def xbox_service_status(_user: dict = Depends(require_user)):
    """Whether a backend Xbox sign-in exists (so gamertag lookups can work)."""
    from app.platforms.xbox_auth import load_refresh_token
    return {"signed_in": bool(config.XBOX_REFRESH_TOKEN or load_refresh_token())}
