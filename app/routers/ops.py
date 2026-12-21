"""Sync, backup and data-export routes.

These read the sync module's live state through app/sync.py's accessors
(sync.sync_progress(), sync.unlock_events()) rather than keeping a copy: the
background sync mutates those objects in place, so a stale snapshot would
freeze the progress view.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from app import backup, config, jobs, sync
from app.db import get_pool
from app.db.export import get_user_export
from app.deps import get_client_factory, require_admin, require_user
from app.http import HttpClientFactory
from app.schemas.ops import (
    BackupsResponse,
    CreateBackupResponse,
    RecentUnlocksResponse,
    SyncProgress,
    SyncTriggerResponse,
    UserExport,
)

router = APIRouter()


@router.get("/api/sync/progress", response_model=SyncProgress)
async def sync_progress(user: dict = Depends(require_user)):
    # Scoped per-user: each account entry carries that account's error string,
    # so serving the whole mapping would show one household member another's
    # sync failures. Admin sees every account (they own the install-wide view).
    # running/started_at stay global — they describe the run itself, which
    # covers every enabled account whoever triggered it.
    progress = sync.sync_progress()
    accounts = progress["accounts"]
    if not user["is_admin"]:
        accounts = {
            key: entry for key, entry in accounts.items()
            if entry.get("user_id") == user["id"]
        }
    return {
        "running": progress["running"],
        "started_at": progress["started_at"],
        "accounts": accounts,
    }


@router.get("/api/unlocks/recent", response_model=RecentUnlocksResponse)
async def recent_unlocks(since: str = "", user: dict = Depends(require_user)):
    """
    Achievement-unlock events collected during syncs, for the frontend to
    poll and toast. Pass `since` back as the `unlocked_at` of the last event
    you've already shown; omit it to get the most recent handful.
    """
    events = [e for e in sync.unlock_events() if e["user_id"] == user["id"]]
    if since:
        events = [e for e in events if e["unlocked_at"] > since]
    return {"events": events[-15:]}


@router.post("/api/sync", status_code=202, response_model=SyncTriggerResponse)
async def trigger_sync(user: dict = Depends(require_user), client_factory: HttpClientFactory = Depends(get_client_factory)):
    if sync._sync_lock.locked():
        raise HTTPException(status_code=409, detail="Sync already in progress")
    jobs.spawn(sync.run_sync(user_id=user["id"], client_factory=client_factory), name="sync:manual")
    return {"status": "started"}


# ── Backups ───────────────────────────────────────────────────────────────────
# Everything Achievist knows — synced achievements and connected-account
# credentials alike — lives in Postgres, so a pg_dump backup covers all of it.


@router.get("/api/backups", response_model=BackupsResponse)
async def get_backups(admin: dict = Depends(require_admin)):
    return {
        "backups": backup.list_backups(),
        "keep_count": config.BACKUP_KEEP_COUNT,
        "interval_hours": config.BACKUP_INTERVAL_HOURS,
    }


@router.post("/api/backups", status_code=201, response_model=CreateBackupResponse)
async def create_backup_now(admin: dict = Depends(require_admin)):
    try:
        path = await backup.create_backup()
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"filename": path.name}


@router.get("/api/backups/{filename}")
async def download_backup(filename: str, admin: dict = Depends(require_admin)):
    try:
        path = backup.resolve_backup_path(filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Backup not found")
    return FileResponse(path, filename=filename, media_type="application/octet-stream")


@router.delete("/api/backups/{filename}", status_code=204)
async def remove_backup(filename: str, admin: dict = Depends(require_admin)):
    try:
        backup.delete_backup(filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    return None


# ── Personal data export ─────────────────────────────────────────────────────
# Self-service, per-user export — anyone can download their own library and
# unlocked achievements as JSON, no admin needed. Not a restorable dump
# (credentials are excluded, and re-importing into the shared game catalog is
# out of scope) — full restore is the admin-level pg_dump/pg_restore above.


@router.get("/api/export", response_model=UserExport)
async def export_my_data(response: Response, user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        data = await get_user_export(conn, user["id"])
    payload = {
        "exported_at": datetime.now(timezone.utc),
        "username": user["username"],
        "display_name": user["display_name"],
        **data,
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"achievist-export-{user['username']}-{stamp}.json"
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return payload
