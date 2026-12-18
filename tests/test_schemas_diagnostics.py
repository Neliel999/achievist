"""
Contract tests for the diagnostics response models (app/schemas/diagnostics.py).
DB-free, like the other model tests (#96): they pin the wire contract — the
log line's `time` stays the exact ISO string the ring buffer stores
("+00:00" suffix, not rewritten to "Z"), and the key sets match what the
handlers return.
"""

from app.schemas.diagnostics import Diagnostics, DiagnosticsLogLine, DiagnosticsLogs


def test_diagnostics_shape():
    d = Diagnostics(
        version="dev", python="3.12.16", platform="linux",
        log_buffer_size=3, log_buffer_capacity=1000,
    )
    assert d.model_dump() == {
        "version": "dev",
        "python": "3.12.16",
        "platform": "linux",
        "log_buffer_size": 3,
        "log_buffer_capacity": 1000,
    }


def test_diagnostics_logs_shape_and_time_string_preserved():
    logs = DiagnosticsLogs.model_validate({
        "lines": [{
            "time": "2026-12-18T10:00:00+00:00",
            "level": "INFO",
            "logger": "app.main",
            "message": "hello",
        }],
        "count": 1,
        "buffer_size": 1,
        "buffer_capacity": 1000,
    })
    line = logs.lines[0]
    assert isinstance(line, DiagnosticsLogLine)
    dumped = logs.model_dump(mode="json")
    # pre-formatted by the ring buffer; the model must not rewrite it to "Z"
    assert dumped["lines"][0]["time"] == "2026-12-18T10:00:00+00:00"
    assert dumped["count"] == 1
