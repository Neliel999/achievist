"""In-memory ring of recent log lines, served by GET /api/diagnostics/logs.

Why: a self-hosted install's log lives in `docker logs` / journald on the
host, which the person who hit the error usually cannot read — so a bug report
starts with "it broke" and no evidence. Keeping the last N lines in the
process lets them open Maintenance → Diagnostics, copy, and paste.

Three properties this module exists to guarantee:

* Bounded. This is a support tool, not log retention: ``MAX_LINES`` and the
  oldest line goes (a ``deque`` with ``maxlen``), and no single message is
  stored beyond ``HARD_CAP``. Logging stays cheap, and a log storm cannot grow
  the process.

* Redacted on READ, then truncated. Scrubbing is value-based (app/redact.py),
  so it needs the whole secret to recognise it — truncating first would ship
  a recognisable fragment of a secret that straddles the cut. The buffer
  therefore stores up to ``HARD_CAP`` characters and ``read()`` scrubs before
  cutting down to ``MAX_MESSAGE_CHARS``. Read time is also when every
  configured secret is known, so a line logged before the config was
  populated is still scrubbed when served.

Scrubbing is a safety net, not a licence to log secrets: code must not format
credentials into log lines in the first place (see app/main.py's admin
migration announcement).

Note the root logger runs at INFO (app/main.py's logging setup), so DEBUG
records are dropped before they reach this handler unless an operator lowers
it — the level filter on GET /api/diagnostics/logs can only narrow that.
"""

import collections
import logging
import threading

from datetime import datetime, timezone

from app.redact import CONFIG_SECRET_ATTRS, config_secret_values, scrub

# Lines kept per process. 1000 lines is a few hundred KB even with long
# tracebacks, and covers a failed sync or a startup that went wrong.
MAX_LINES = 1000

# What read() hands out per message.
MAX_MESSAGE_CHARS = 8000

# What emit() keeps. Must stay well above MAX_MESSAGE_CHARS: a secret that
# straddles the read()-time cut has to be complete in the buffer, or the
# value-based replacement cannot recognise it and a fragment leaks. 64 KiB is
# still a hard ceiling, so a runaway traceback cannot sit in memory in full.
HARD_CAP = 64_000

_TRUNCATED = "\n… (truncated)"

# Kept as a module attribute for the endpoints' documentation and the tests;
# the canonical list (GW2_API_KEY included) lives in app/redact.py.
_SECRET_ATTRS = CONFIG_SECRET_ATTRS


def _secret_values() -> list[str]:
    return config_secret_values()


def redact(line: str) -> str:
    """Scrub configured secrets and field-shaped secrets out of one line."""
    return scrub(line, *_secret_values())


def _parse_level(level: str | None) -> int | None:
    """Minimum-level filter: None/"ALL" means no filtering."""
    if not level:
        return None
    name = level.strip().upper()
    if name == "ALL":
        return None
    value = logging.getLevelName(name)  # an int for known names, a str otherwise
    if not isinstance(value, int):
        raise ValueError(f"unknown log level: {level!r}")
    return value


class RingBufferHandler(logging.Handler):
    """Keep the last `maxlen` records as {time, level, logger, message} dicts."""

    def __init__(self, maxlen: int = MAX_LINES):
        super().__init__()
        self.maxlen = maxlen
        self._records: collections.deque[dict] = collections.deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            # format() rather than getMessage(): it appends the traceback of
            # any attached exc_info, which is the part worth reading. Only a
            # hard size ceiling here — redaction and the readable cut happen
            # in read(), where the secrets are known (see module docstring).
            message = self.format(record)[:HARD_CAP]
            entry = {
                "time": datetime.fromtimestamp(
                    record.created, tz=timezone.utc
                ).isoformat(timespec="seconds"),
                "level": record.levelname,
                "levelno": record.levelno,
                "logger": record.name,
                "message": message,
            }
        except Exception:  # a logging handler must never raise into its caller
            self.handleError(record)
            return
        with self._lock:
            self._records.append(entry)

    def size(self) -> int:
        with self._lock:
            return len(self._records)

    def read(self, level: str | None = None, limit: int = 200) -> list[dict]:
        """Oldest-first, at most `limit` lines, every secret scrubbed.

        Raises ValueError for an unknown level name so callers can answer 400
        rather than silently returning the wrong selection.
        """
        threshold = _parse_level(level)
        with self._lock:
            snapshot = list(self._records)
        if threshold is not None:
            snapshot = [e for e in snapshot if e["levelno"] >= threshold]
        if limit and limit > 0:
            snapshot = snapshot[-limit:]
        # One config snapshot per read, so every returned line is scrubbed
        # against the same secrets.
        secrets = _secret_values()
        lines = []
        for e in snapshot:
            message = scrub(e["message"], *secrets)
            if len(message) > MAX_MESSAGE_CHARS:
                message = message[:MAX_MESSAGE_CHARS] + _TRUNCATED
            lines.append(
                {
                    "time": e["time"],
                    "level": e["level"],
                    "logger": e["logger"],
                    "message": message,
                }
            )
        return lines


# The process-wide buffer. app/main.py attaches it to the root logger in its
# logging setup; the diagnostics routes read it.
_handler = RingBufferHandler()


def install(handler: RingBufferHandler | None = None) -> RingBufferHandler:
    """Attach the buffer to the root logger. Idempotent."""
    handler = handler or _handler
    root = logging.getLogger()
    if handler not in root.handlers:
        root.addHandler(handler)
    return handler


def read(level: str | None = None, limit: int = 200) -> list[dict]:
    return _handler.read(level=level, limit=limit)


def size() -> int:
    return _handler.size()
