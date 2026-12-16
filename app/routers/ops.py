"""Sync, backup and data-export routes.

These read the sync module's live state through app/sync.py's accessors
(sync.sync_progress(), sync.unlock_events()) rather than keeping a copy: the
background sync mutates those objects in place, so a stale snapshot would
freeze the progress view.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse

from app import backup, config, jobs, sync
from app.db import get_pool
from app.db.export import get_user_export
from app.deps import require_admin, require_user

router = APIRouter()


@router.get("/api/sync/progress")
async def sync_progress(user: dict = Depends(require_user)):
    # Not scoped per-user: this reflects whatever background sync is
    # currently running (which could be another family member's, or the
    # scheduled all-accounts job), not just this user's. Acceptable for
    # now — it only exposes platform names and progress counts, not
    # account data — but a genuinely per-user progress view would need its
    # own tracking structure rather than this single global dict.
    return sync.sync_progress()


@router.get("/api/unlocks/recent")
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


@router.post("/api/sync", status_code=202)
async def trigger_sync(user: dict = Depends(require_user)):
    if sync._sync_lock.locked():
        raise HTTPException(status_code=409, detail="Sync already in progress")
    jobs.spawn(sync.run_sync(user_id=user["id"]), name="sync:manual")
    return {"status": "started"}


# ── Backups ───────────────────────────────────────────────────────────────────
# Everything Achievist knows — synced achievements and connected-account
# credentials alike — lives in Postgres, so a pg_dump backup covers all of it.


@router.get("/api/backups")
async def get_backups(admin: dict = Depends(require_admin)):
    return {
        "backups": backup.list_backups(),
        "keep_count": config.BACKUP_KEEP_COUNT,
        "interval_hours": config.BACKUP_INTERVAL_HOURS,
    }


@router.post("/api/backups", status_code=201)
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


@router.get("/api/export")
async def export_my_data(user: dict = Depends(require_user)):
    pool = await get_pool()
    async with pool.connection() as conn:
        data = await get_user_export(conn, user["id"])
    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "username": user["username"],
        "display_name": user["display_name"],
        **data,
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"achievist-export-{user['username']}-{stamp}.json"
    return JSONResponse(
        content=jsonable_encoder(payload),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
