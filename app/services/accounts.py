"""Connected-account service: resolve credentials and persist an account.

The handler in app/routers/accounts.py only reads the payload and maps
ServiceError to HTTP; platform lookup, credential merging/validation and the
DB writes live here. DB access goes through the app.db modules (imported here
as modules, not names, so tests can monkeypatch the query functions where
they are defined).
"""

from app.db import get_pool
from app.db.repositories import accounts as accounts_db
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
