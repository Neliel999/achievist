"""Platform and connected-account routes: schemas, linking, service sign-in.

The static /api/platforms and /api/accounts routes are declared before
/api/accounts/{account_id} on purpose — Starlette matches in registration
order, and the parameterized route would otherwise swallow them (asserted in
tests/test_route_inventory.py).
"""

from fastapi import APIRouter, Depends, HTTPException

from app import config, jobs, sync
from app.db import get_pool
from app.db.accounts import (
    delete_account,
    delete_other_accounts_for_platform,
    get_account,
    get_account_by_key,
    list_accounts as db_list_accounts,
    upsert_account,
)
from app.db.admin import (
    delete_platform_games,
    list_duplicate_xbox_game_groups,
    list_duplicate_xbox_game_rows,
    list_xbox_accounts_by_game_count,
)
from app.deps import get_client_factory, require_admin, require_user
from app.http import HttpClientFactory
from app.platforms import PLATFORMS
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
    platform = (payload.get("platform") or "").strip()
    platform_cls = PLATFORMS.get(platform)
    if not platform_cls:
        raise HTTPException(status_code=400, detail=f"Unknown platform '{platform}'")

    raw_creds = payload.get("credentials") or {}
    # Drop blanks and masked placeholders so an unchanged secret keeps its value.
    creds = {
        k: v for k, v in raw_creds.items()
        if isinstance(v, str) and v.strip() and v.strip() != "••••••"
    }
    # external_id comes from a dedicated field, the credentials, or a fixed default
    external_id = (
        payload.get("external_id")
        or creds.pop("external_id", None)
        or platform_cls.EXTERNAL_ID
        or creds.get("username")  # RA: default target user to the account username
    )
    if not external_id:
        raise HTTPException(status_code=400, detail="external_id is required for this platform")

    pool = await get_pool()
    async with pool.connection() as conn:
        # Merge with any existing credentials so editing one field doesn't wipe the rest.
        existing = await get_account_by_key(conn, user["id"], platform, str(external_id))
        merged = {**(existing["credentials"] if existing else {}), **creds}

        # Validate required fields against the merged result (skip external_id).
        for field in platform_cls.CONNECT_FIELDS:
            if field["name"] == "external_id":
                continue
            if field.get("required") and not merged.get(field["name"]):
                raise HTTPException(status_code=400, detail=f"Missing required field: {field['label']}")

        await delete_other_accounts_for_platform(conn, user["id"], platform, str(external_id))
        account_id = await upsert_account(conn, user["id"], platform, str(external_id), merged)
    return {"id": account_id, "status": "connected"}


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
async def sync_account(account_id: int, user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    if sync._sync_lock.locked():
        raise HTTPException(status_code=409, detail="Sync already in progress")
    pool = await get_pool()
    async with pool.connection() as conn:
        acct = await get_account(conn, account_id, user["id"])
    if not acct:
        raise HTTPException(status_code=404, detail="Account not found")
    jobs.spawn(sync.run_sync(account_id=account_id, client_factory=client_factory), name="sync:account")
    return {"status": "started"}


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
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await list_xbox_accounts_by_game_count(conn, user["id"])
        if len(rows) <= 1:
            return {"status": "ok", "removed": 0, "kept": rows[0]["external_id"] if rows else None}
        keep = rows[0]
        removed = []
        for r in rows[1:]:
            await delete_account(conn, r["id"], user["id"])
            removed.append(r["external_id"])
    return {"status": "ok", "kept": keep["external_id"], "kept_games": keep["games"], "removed": removed}


@router.post("/api/xbox-dedup-games", response_model=XboxDedupGamesResponse)
async def xbox_dedup_games(admin: dict = Depends(require_admin)):
    """
    Merge duplicate Xbox games: Xbox's titleHistory returns a separate titleId
    per platform release of the same game (e.g. console vs PC/Game Pass), which
    show up as visual duplicates. For each set of platform_games sharing the
    same (lowercased) name, keep the one with the most achievements earned and
    delete the rest.
    """
    pool = await get_pool()
    merged = []
    async with pool.connection() as conn:
        groups = await list_duplicate_xbox_game_groups(conn)
        for g in groups:
            ids = g["ids"]
            rows = await list_duplicate_xbox_game_rows(conn, ids)
            keep_id = rows[0]["id"]
            remove_ids = [r["id"] for r in rows[1:]]
            if remove_ids:
                await delete_platform_games(conn, remove_ids)
            merged.append({"name": g["names"][0], "kept": keep_id, "removed": remove_ids})
    return {"status": "ok", "merged": merged}


@router.get("/api/psn-service-status", response_model=ServiceStatus)
async def psn_service_status(_user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """Whether the backend PlayStation session is present and still valid."""
    from app.psn_auth import service_ticket_valid
    return {"signed_in": await service_ticket_valid(client_factory)}


@router.post("/api/psn-service-ticket", response_model=PsnServiceTicketResponse)
async def psn_service_ticket(payload: dict, admin: dict = Depends(require_admin), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """
    Store the backend PlayStation credential from an npsso token.
    Body: {"npsso": "<64-char token from ca.account.sony.com/api/v1/ssocookie>"}

    Admin-only: this overwrites the install-wide /data/psn_refresh_token.txt
    that every account's PSN sync reads, so any signed-in family member could
    otherwise re-point the household's PlayStation sign-in at their account.
    """
    from app.psn_auth import exchange_npsso
    npsso = (payload.get("npsso") or "").strip()
    if not npsso:
        raise HTTPException(status_code=400, detail="npsso is required")
    try:
        await exchange_npsso(npsso, client_factory)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "ok", "message": "PlayStation session saved. You can now add accounts by Online ID."}


@router.get("/api/xbox-service-status", response_model=ServiceStatus)
async def xbox_service_status(_user: dict = Depends(require_user)):
    """Whether a backend Xbox sign-in exists (so gamertag lookups can work)."""
    from app.xbox_auth import load_refresh_token
    return {"signed_in": bool(config.XBOX_REFRESH_TOKEN or load_refresh_token())}
