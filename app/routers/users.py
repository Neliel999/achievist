"""User management (admin) and own-profile routes."""

from fastapi import APIRouter, Depends, HTTPException

from app import auth, db
from app.deps import require_admin, require_user

router = APIRouter()


@router.get("/api/users")
async def list_users(admin: dict = Depends(require_admin)):
    pool = await db.get_pool()
    async with pool.connection() as conn:
        return await db.list_users(conn)


@router.post("/api/users")
async def create_user_account(payload: dict, admin: dict = Depends(require_admin)):
    """Admin-only: create an account for a family member (e.g. a child)."""
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    if not username or len(password) < 8:
        raise HTTPException(status_code=400, detail="Username required; password must be 8+ characters")
    pool = await db.get_pool()
    async with pool.connection() as conn:
        if await db.get_user_by_username(conn, username):
            raise HTTPException(status_code=400, detail="That username is already taken")
        user = await db.create_user(
            conn, username, auth.hash_password(password),
            display_name=payload.get("display_name"), is_admin=bool(payload.get("is_admin")),
        )
        return user


@router.delete("/api/users/{user_id}")
async def delete_user_account(user_id: int, admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Can't delete your own account while logged in as it")
    pool = await db.get_pool()
    async with pool.connection() as conn:
        await db.delete_user(conn, user_id)
    return {"status": "ok"}


@router.get("/api/profile")
async def get_profile(user: dict = Depends(require_user)):
    return {
        "display_name": user["display_name"],
        "avatar_url": user["avatar_url"],
        "background_url": user["background_url"],
        "share_stats": user["share_stats"],
    }


@router.put("/api/profile")
async def update_profile(payload: dict, user: dict = Depends(require_user)):
    display_name = (payload.get("display_name") or "").strip() or None
    avatar_url = (payload.get("avatar_url") or "").strip() or None
    background_url = (payload.get("background_url") or "").strip() or None
    share_stats = bool(payload.get("share_stats"))
    pool = await db.get_pool()
    async with pool.connection() as conn:
        await db.update_user_profile(conn, user["id"], display_name, avatar_url, share_stats, background_url)
    return {
        "display_name": display_name,
        "avatar_url": avatar_url,
        "background_url": background_url,
        "share_stats": share_stats,
    }
