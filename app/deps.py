"""FastAPI auth dependencies, resolved from the session cookie.

Kept apart from app.main so routes (and any future router modules) can depend on
them without importing the whole application.
"""

from fastapi import Cookie, Depends, HTTPException

from app.db import get_pool
from app.db.users import get_session_user

async def get_current_user(achievist_session: str | None = Cookie(None)) -> dict | None:
    if not achievist_session:
        return None
    pool = await get_pool()
    async with pool.connection() as conn:
        return await get_session_user(conn, achievist_session)


async def require_user(user: dict | None = Depends(get_current_user)) -> dict:
    if not user:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


async def require_admin(user: dict = Depends(require_user)) -> dict:
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
