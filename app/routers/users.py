"""User management (admin) and own-profile routes."""

from fastapi import APIRouter, Depends, HTTPException

from app import auth
from app.db import get_pool
from app.db.repositories.users import (
    create_user,
    delete_user,
    get_user_by_username,
    list_users as db_list_users,
    update_user_profile,
)
from app.deps import require_admin, require_user
from app.schemas.common import StatusOk
from app.schemas.users import Profile, User, UserListItem

router = APIRouter()


@router.get("/api/users", response_model=list[UserListItem])
async def list_users(admin: dict = Depends(require_admin)):
    pool = await get_pool()
    async with pool.connection() as conn:
        return await db_list_users(conn)


@router.post("/api/users", response_model=User)
async def create_user_account(payload: dict, admin: dict = Depends(require_admin)):
    """Admin-only: create an account for a family member (e.g. a child)."""
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    if not username or len(password) < 8:
        raise HTTPException(status_code=400, detail="Username required; password must be 8+ characters")
    pool = await get_pool()
    async with pool.connection() as conn:
        if await get_user_by_username(conn, username):
            raise HTTPException(status_code=400, detail="That username is already taken")
        user = await create_user(
            conn, username, auth.hash_password(password),
            display_name=payload.get("display_name"), is_admin=bool(payload.get("is_admin")),
        )
        return user


@router.delete("/api/users/{user_id}", response_model=StatusOk)
async def delete_user_account(user_id: int, admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Can't delete your own account while logged in as it")
    pool = await get_pool()
    async with pool.connection() as conn:
        await delete_user(conn, user_id)
    return {"status": "ok"}


@router.get("/api/profile", response_model=Profile)
async def get_profile(user: dict = Depends(require_user)):
    return {
        "display_name": user["display_name"],
        "avatar_url": user["avatar_url"],
        "background_url": user["background_url"],
        "share_stats": user["share_stats"],
    }


@router.put("/api/profile", response_model=Profile)
async def update_profile(payload: dict, user: dict = Depends(require_user)):
    display_name = (payload.get("display_name") or "").strip() or None
    avatar_url = (payload.get("avatar_url") or "").strip() or None
    background_url = (payload.get("background_url") or "").strip() or None
    share_stats = bool(payload.get("share_stats"))
    pool = await get_pool()
    async with pool.connection() as conn:
        await update_user_profile(conn, user["id"], display_name, avatar_url, share_stats, background_url)
    return {
        "display_name": display_name,
        "avatar_url": avatar_url,
        "background_url": background_url,
        "share_stats": share_stats,
    }
