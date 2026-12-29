"""Sign-in flows that hand back a credential: Xbox device code, GOG auth code."""

import logging

from fastapi import APIRouter, Depends, HTTPException

from app.db import get_pool
from app.db.repositories.accounts import delete_other_accounts_for_platform, upsert_account
from app.deps import require_admin, require_user
from app.schemas.setup import (
    GogSetupResponse,
    GogSetupSubmitResponse,
    XboxSetupPollResponse,
    XboxSetupResponse,
)

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/xbox-setup", response_model=XboxSetupResponse)
async def xbox_setup(admin: dict = Depends(require_admin)):
    """Start device code flow. Returns a user_code to enter at microsoft.com/devicelogin.

    Admin-only: the token this flow ends up storing is the install-wide
    xbox_refresh_token.txt in config.DATA_DIR that every account's Xbox sync reads, so
    whoever starts the flow re-points the household's sign-in.
    """
    from app.platforms.xbox_auth import start_device_flow
    try:
        data = await start_device_flow()
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    missing = [
        field for field in ("user_code", "verification_uri", "device_code")
        if not data.get(field)
    ]
    if missing:
        raise HTTPException(
            status_code=502,
            detail=f"Xbox device code response is missing required field(s): {', '.join(missing)}",
        )
    return {
        "user_code": data["user_code"],
        "verification_uri": data["verification_uri"],
        "device_code": data["device_code"],
        "expires_in_seconds": data.get("expires_in"),
        "interval": data.get("interval", 5),
        "instructions": (
            f"Go to {data['verification_uri']} and enter code {data['user_code']}. "
            f"Then poll GET /api/xbox-setup-poll?device_code=<device_code> every {data.get('interval', 5)}s until status=done."
        ),
    }


@router.get(
    "/api/xbox-setup-poll",
    response_model=XboxSetupPollResponse,
    # The pending body is exactly {"status": "pending"} — fields the handler
    # doesn't set must not be emitted as nulls on the wire.
    response_model_exclude_unset=True,
)
async def xbox_setup_poll(device_code: str, admin: dict = Depends(require_admin)):
    """Poll for device code flow completion. Call repeatedly until status=done.

    Admin-only for the same reason as /api/xbox-setup, and because the done
    response echoes the fresh refresh token back (env_hint).
    """
    from app.platforms.xbox_auth import poll_device_flow, get_tokens
    try:
        refresh_token = await poll_device_flow(device_code)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if refresh_token is None:
        return {"status": "pending"}
    try:
        tokens = await get_tokens(refresh_token)
        xuid = tokens.xuid
    except Exception as e:
        xuid = "unknown"
        log.warning("Could not fetch XUID after auth: %s", e)
    return {
        "status": "done",
        "xuid": xuid,
        "message": "Xbox authenticated successfully. The refresh token has been saved. Run a sync to import your games.",
        "env_hint": f"You can also set XBOX_REFRESH_TOKEN={refresh_token} in your .env for persistence across container recreations.",
    }


@router.get("/api/gog-setup", response_model=GogSetupResponse)
async def gog_setup(_user: dict = Depends(require_user)):
    """
    Start GOG sign-in: returns the GOG authorize URL to open in a browser.

    GOG's public Galaxy client has a fixed redirect_uri
    (embed.gog.com/on_login_success?origin=client) and no device-code flow, so
    after logging in the user lands on a GOG page whose URL contains ?code=...
    — they paste that code/URL back via POST /api/gog-setup.
    """
    from app.platforms import gog_auth
    return {"authorize_url": gog_auth.authorize_url()}


@router.post("/api/gog-setup", response_model=GogSetupSubmitResponse)
async def gog_setup_submit(payload: dict, user: dict = Depends(require_user)):
    """
    Exchange a pasted GOG authorization code for tokens and connect the account.
    Body: {"code": "<code or full on_login_success URL>"}
    The account is keyed by the numeric GOG user id; tokens are stored in its
    credentials JSON (masked in API responses via SECRET_CRED_KEYS).
    """
    from app.platforms import gog_auth
    try:
        code = gog_auth.extract_code(payload.get("code") or "")
        tokens = await gog_auth.exchange_code(code)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    user_id = str(tokens.get("user_id") or "")
    if not user_id:
        raise HTTPException(status_code=400, detail="GOG token response had no user_id")
    creds = gog_auth.creds_from_token_response(tokens)
    user_data = await gog_auth.fetch_user_data(creds["access_token"])
    username = user_data.get("username") or None
    pool = await get_pool()
    async with pool.connection() as conn:
        await delete_other_accounts_for_platform(conn, user["id"], "gog", user_id)
        account_id = await upsert_account(conn, user["id"], "gog", user_id, creds, display_name=username)
        await conn.commit()
    return {"status": "connected", "id": account_id, "external_id": user_id, "username": username}
