"""Connected-account services: persist accounts, trigger syncs, dedupe Xbox.

The handlers in app/routers/accounts.py only read the payload/current user and
map ServiceError to HTTP; platform lookup, credential merging/validation, the
DB writes, background sync spawning and the admin maintenance loops live here.
DB access goes through the app.db modules (imported here as modules, not
names, so tests can monkeypatch the query functions where they are defined).
"""

from app import jobs
from app.db import get_pool
from app.db.queries import admin as admin_db
from app.db.repositories import accounts as accounts_db
from app.db.repositories import admin as admin_repo
from app.platforms import PLATFORMS
from app.services import ServiceError


async def connect_account(payload: dict, user: dict) -> dict:
    """
    Connect (or update) an account for the logged-in user.
    Body: {"platform": "steam", "external_id": "...", "credentials": {...}}
    For fixed-identity platforms (gw2, xbox, ubisoft) external_id is optional.
    """
    platform = (payload.get("platform") or "").strip()
    platform_cls = PLATFORMS.get(platform)
    if not platform_cls:
        raise ServiceError(400, f"Unknown platform '{platform}'")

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
        raise ServiceError(400, "external_id is required for this platform")

    pool = await get_pool()
    async with pool.connection() as conn:
        # Merge with any existing credentials so editing one field doesn't wipe the rest.
        existing = await accounts_db.get_account_by_key(conn, user["id"], platform, str(external_id))
        merged = {**(existing["credentials"] if existing else {}), **creds}

        # Validate required fields against the merged result (skip external_id).
        for field in platform_cls.CONNECT_FIELDS:
            if field["name"] == "external_id":
                continue
            if field.get("required") and not merged.get(field["name"]):
                raise ServiceError(400, f"Missing required field: {field['label']}")

        await accounts_db.delete_other_accounts_for_platform(conn, user["id"], platform, str(external_id))
        account_id = await accounts_db.upsert_account(conn, user["id"], platform, str(external_id), merged)
    return {"id": account_id, "status": "connected"}


async def sync_account(sync_service, account_id: int, user_id: int) -> dict:
    """Spawn a background sync for one account owned by the user."""
    if sync_service.is_running():
        raise ServiceError(409, "Sync already in progress")
    pool = await get_pool()
    async with pool.connection() as conn:
        acct = await accounts_db.get_account(conn, account_id, user_id)
    if not acct:
        raise ServiceError(404, "Account not found")
    jobs.spawn(sync_service.run(account_id=account_id), name="sync:account")
    return {"status": "started"}


async def xbox_dedup(user_id: int) -> dict:
    """
    Consolidate this user's duplicate Xbox accounts: keep the linked account
    with the most stored games and delete the others (removes duplicate
    library entries).
    """
    pool = await get_pool()
    async with pool.connection() as conn:
        rows = await admin_db.list_xbox_accounts_by_game_count(conn, user_id)
        if len(rows) <= 1:
            return {"status": "ok", "removed": 0, "kept": rows[0]["external_id"] if rows else None}
        keep = rows[0]
        removed = []
        for r in rows[1:]:
            await accounts_db.delete_account(conn, r["id"], user_id)
            removed.append(r["external_id"])
    return {"status": "ok", "kept": keep["external_id"], "kept_games": keep["games"], "removed": removed}


async def xbox_dedup_games() -> dict:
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
        groups = await admin_db.list_duplicate_xbox_game_groups(conn)
        for g in groups:
            ids = g["ids"]
            rows = await admin_db.list_duplicate_xbox_game_rows(conn, ids)
            keep_id = rows[0]["id"]
            remove_ids = [r["id"] for r in rows[1:]]
            if remove_ids:
                await admin_repo.delete_platform_games(conn, remove_ids)
            merged.append({"name": g["names"][0], "kept": keep_id, "removed": remove_ids})
    return {"status": "ok", "merged": merged}


async def psn_service_ticket(npsso: str | None) -> dict:
    """
    Store the backend PlayStation credential from an npsso token.
    Body: {"npsso": "<64-char token from ca.account.sony.com/api/v1/ssocookie>"}

    Admin-only: this overwrites the install-wide PSN refresh token file in
    config.DATA_DIR that every account's PSN sync reads, so any signed-in
    family member could otherwise re-point the household's PlayStation
    sign-in at their account.
    """
    from app.platforms.psn_auth import exchange_npsso
    npsso = (npsso or "").strip()
    if not npsso:
        raise ServiceError(400, "npsso is required")
    try:
        await exchange_npsso(npsso)
    except RuntimeError as e:
        raise ServiceError(400, str(e))
    return {"status": "ok", "message": "PlayStation session saved. You can now add accounts by Online ID."}


async def disconnect_account(account_id: int, user_id: int) -> None:
    """Remove one of the user's linked accounts (404 when it is not theirs)."""
    pool = await get_pool()
    async with pool.connection() as conn:
        acct = await accounts_db.get_account(conn, account_id, user_id)
        if not acct:
            raise ServiceError(404, "Account not found")
        await accounts_db.delete_account(conn, account_id, user_id)
