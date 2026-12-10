"""Diagnostics: what the *server* thinks its state and recent log were.

Admin-only. A log line can carry other family members' usernames, platform
errors and, if some code path slipped, credentials — and the whole point of
these routes is a copy-paste bug report, which leaves the machine. So: admin
gate, and every returned line goes through app/logbuf.redact().
"""

import sys

from fastapi import APIRouter, Depends, HTTPException, Query

from app import config, logbuf
from app.deps import require_admin

router = APIRouter()


@router.get("/api/diagnostics")
async def diagnostics(user: dict = Depends(require_admin)):
    """Install-level facts for a bug report, none of them user data."""
    return {
        "version": config.APP_VERSION,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "log_buffer_size": logbuf.size(),
        "log_buffer_capacity": logbuf.MAX_LINES,
    }


@router.get("/api/diagnostics/logs")
async def diagnostics_logs(
    limit: int = Query(200, ge=1, le=logbuf.MAX_LINES),
    level: str | None = Query(
        None, description="Minimum level to include: DEBUG, INFO, WARNING, ERROR, CRITICAL"
    ),
    user: dict = Depends(require_admin),
):
    """The last `limit` buffered log lines, oldest first, secrets scrubbed."""
    try:
        lines = logbuf.read(level=level, limit=limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "lines": lines,
        "count": len(lines),
        "buffer_size": logbuf.size(),
        "buffer_capacity": logbuf.MAX_LINES,
    }
