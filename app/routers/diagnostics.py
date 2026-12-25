"""Diagnostics: what the *server* thinks its state and recent log were.

Admin-only. A log line can carry other family members' usernames, platform
errors and, if some code path slipped, credentials — and the whole point of
these routes is a copy-paste bug report, which leaves the machine. So: admin
gate, no-store (the payload must not land in a browser or proxy cache), and
every returned line goes through app/logbuf.read()'s scrubbing.
"""

import sys

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app import config, logbuf
from app.deps import require_admin
from app.schemas.diagnostics import Diagnostics, DiagnosticsLogs
from app.services import ServiceError
from app.services import diagnostics as diagnostics_service

router = APIRouter()


@router.get("/api/diagnostics", response_model=Diagnostics)
async def diagnostics(response: Response, user: dict = Depends(require_admin)):
    """Install-level facts for a bug report, none of them user data."""
    response.headers["Cache-Control"] = "no-store"
    return {
        "version": config.APP_VERSION,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "log_buffer_size": logbuf.size(),
        "log_buffer_capacity": logbuf.MAX_LINES,
    }


@router.get("/api/diagnostics/logs", response_model=DiagnosticsLogs)
async def diagnostics_logs(
    response: Response,
    limit: int = Query(200, ge=1, le=logbuf.MAX_LINES),
    level: str | None = Query(
        None, description="Minimum level to include: DEBUG, INFO, WARNING, ERROR, CRITICAL"
    ),
    user: dict = Depends(require_admin),
):
    """The last `limit` buffered log lines, oldest first, secrets scrubbed.

    Every stored account credential (multi-user UI included) is scrubbed by
    value, so a secret that reaches a log line without a recognizable field
    name still never leaves the server.
    """
    response.headers["Cache-Control"] = "no-store"
    try:
        return await diagnostics_service.get_logs(limit=limit, level=level)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
