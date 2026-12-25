"""Session and login routes: status, first-run setup, login and logout."""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response

from app import auth
from app.db import get_pool
from app.db.users import (
    count_users,
    create_user,
    delete_session,
)
from app.deps import get_current_user
from app.schemas.auth import AuthLoginResponse, AuthSetupResponse, AuthStatus
from app.schemas.common import StatusOk
from app.services import ServiceError
from app.services import auth as auth_service

router = APIRouter()


# ── Auth ──────────────────────────────────────────────────────────────────
# Phase 1 of multi-user support: users/sessions exist and login works, but
# most endpoints below this point don't filter by the logged-in user yet
# (that's a separate, larger follow-up). The auth dependencies
# (get_current_user/require_user/require_admin) live in app/deps.py.


@router.get("/api/auth/status", response_model=AuthStatus)
async def auth_status(user: dict | None = Depends(get_current_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        needs_setup = (await count_users(conn)) == 0
    return {"logged_in": user is not None, "user": user, "needs_setup": needs_setup}


@router.post("/api/auth/setup", response_model=AuthSetupResponse)
async def auth_setup(payload: dict, request: Request, response: Response):
    """Create the first (admin) account. Only allowed while no users exist."""
    pool = await get_pool()
    async with pool.connection() as conn:
        if (await count_users(conn)) > 0:
            raise HTTPException(status_code=400, detail="Setup already completed")
        username = (payload.get("username") or "").strip()
        password = payload.get("password") or ""
        if not username or len(password) < 8:
            raise HTTPException(status_code=400, detail="Username required; password must be 8+ characters")
        user = await create_user(conn, username, auth.hash_password(password), is_admin=True)
        await _start_session(conn, request, response, user["id"])
        return {"id": user["id"], "username": user["username"], "is_admin": True}


@router.post("/api/auth/login", response_model=AuthLoginResponse)
async def auth_login(payload: dict, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"
    try:
        result = await auth_service.login(
            payload.get("username") or "", payload.get("password") or "", client_ip,
        )
    except ServiceError as e:
        raise HTTPException(
            status_code=e.status_code, detail=e.detail, headers=getattr(e, "headers", None),
        )
    _set_session_cookie(request, response, result["token"])
    return result["user"]


@router.post("/api/auth/logout", response_model=StatusOk)
async def auth_logout(
    request: Request, response: Response, achievist_session: str | None = Cookie(None),
):
    if achievist_session:
        pool = await get_pool()
        async with pool.connection() as conn:
            await delete_session(conn, achievist_session)
    # Same flags as when it was set: a mismatch can leave the cookie in place
    # in some browsers, so the session token would linger client-side even
    # though the server row is gone.
    response.delete_cookie(
        auth.SESSION_COOKIE, httponly=True, samesite="lax", secure=auth.cookie_secure(request),
    )
    return {"status": "ok"}


async def _start_session(conn, request: Request, response: Response, user_id: int) -> None:
    token = await auth_service.start_session(conn, user_id)
    _set_session_cookie(request, response, token)


def _set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        auth.SESSION_COOKIE, token,
        max_age=auth.SESSION_TTL_DAYS * 24 * 3600,
        httponly=True, samesite="lax",
        # Over https this stops the browser ever sending the session over
        # plain http, including on a downgraded link an attacker forces.
        secure=auth.cookie_secure(request),
    )
