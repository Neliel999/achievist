"""Response models for the admin diagnostics routes (app/routers/diagnostics.py).

Shapes mirror frontend/src/types.ts (Diagnostics, DiagnosticsLogs,
DiagnosticsLogLine). Log lines come from the in-memory ring buffer
(app/logbuf.py), which pre-formats `time` as an ISO string — kept a plain
string so the wire bytes don't move.
"""

from pydantic import BaseModel


class Diagnostics(BaseModel):
    version: str
    python: str
    platform: str
    log_buffer_size: int
    log_buffer_capacity: int


class DiagnosticsLogLine(BaseModel):
    time: str
    level: str
    logger: str
    message: str


class DiagnosticsLogs(BaseModel):
    lines: list[DiagnosticsLogLine]
    count: int
    buffer_size: int
    buffer_capacity: int
