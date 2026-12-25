"""Login service: throttling, password verification and session creation.

The handler in app/routers/auth.py only parses the payload, maps ServiceError
to HTTP and sets the session cookie; everything security-relevant about
authenticating a user lives here.
"""

from datetime import datetime, timedelta, timezone

from app import auth, ratelimit
from app.db import get_pool
from app.db import users as users_db
from app.services import ServiceError


class _RateLimited(ServiceError):
    """429 carrying the Retry-After header the router must send."""

    def __init__(self, wait: int):
        super().__init__(429, "Too many failed attempts. Try again shortly.")
        self.headers = {"Retry-After": str(wait)}


async def start_session(conn, user_id: int) -> str:
    """Create a session row for `user_id` and return its token."""
    token = auth.new_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=auth.SESSION_TTL_DAYS)
    await users_db.create_session(conn, token, user_id, expires_at)
    return token


async def login(username: str, password: str, client_ip: str) -> dict:
    """Authenticate a login, returning {"token", "user"} or raising ServiceError."""
    username = (username or "").strip()
    password = password or ""

    ukey = ratelimit.user_key(username)
    ikey = ratelimit.ip_key(client_ip)

    # Checked before the password is verified, so a locked-out attacker cannot
    # keep the server busy hashing.
    wait = max(ratelimit.limiter.retry_after(ukey), ratelimit.limiter.retry_after(ikey))
    if wait:
        raise _RateLimited(wait)

    pool = await get_pool()
    async with pool.connection() as conn:
        user = await users_db.get_user_by_username(conn, username)
        # Verify against a dummy hash when the user does not exist, so an
        # unknown username takes the same ~PBKDF2 time as a wrong password.
        # Returning early instead would time-leak which accounts are real.
        stored = user["password_hash"] if user else auth.DUMMY_HASH
        ok = auth.verify_password(password, stored)
        if not user or not ok:
            ratelimit.limiter.record_failure(
                ukey,
                max_attempts=ratelimit.USER_MAX_ATTEMPTS,
                window=ratelimit.USER_WINDOW_SECONDS,
                lockout=ratelimit.USER_LOCKOUT_SECONDS,
            )
            ratelimit.limiter.record_failure(
                ikey,
                max_attempts=ratelimit.IP_MAX_ATTEMPTS,
                window=ratelimit.IP_WINDOW_SECONDS,
                lockout=ratelimit.IP_LOCKOUT_SECONDS,
            )
            raise ServiceError(401, "Invalid username or password")

        ratelimit.limiter.reset(ukey)
        ratelimit.limiter.reset(ikey)
        token = await start_session(conn, user["id"])

    return {
        "token": token,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "display_name": user["display_name"],
            "avatar_url": user["avatar_url"],
            "is_admin": user["is_admin"],
        },
    }
