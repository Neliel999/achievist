"""In-memory ring of recent log lines, served by GET /api/diagnostics/logs.

Why: a self-hosted install's log lives in `docker logs` / journald on the
host, which the person who hit the error usually cannot read — so a bug report
starts with "it broke" and no evidence. Keeping the last N lines in the
process lets them open Maintenance → Diagnostics, copy, and paste.

Two properties this module exists to guarantee:

* Bounded. This is a support tool, not log retention: ``MAX_LINES`` and the
  oldest line goes (a ``deque`` with ``maxlen``). Logging stays cheap, and a
  log storm cannot grow the process.

* Redacted on READ. Every configured secret value (app/config.py) is scrubbed
  by exact match, plus field-shaped patterns (``password=``, ``token:``,
  ``npsso=``, URL userinfo, bearer headers) for anything that arrives through
  a message template rather than a config value. Read time and not write time
  on purpose: config values are only all known at read time, so a line logged
  early (import order, a pre-migration state) is still scrubbed when served.

Scrubbing is a safety net, not a licence to log secrets: code must not format
credentials into log lines in the first place (see app/main.py's admin
migration announcement).

Note the root logger runs at INFO (app/main.py's logging setup), so DEBUG
records are dropped before they reach this handler unless an operator lowers
it — the level filter on GET /api/diagnostics/logs can only narrow that.
"""

import collections
import logging
import re
import threading
import urllib.parse

from datetime import datetime, timezone

# Lines kept per process. 1000 lines is a few hundred KB even with long
# tracebacks, and covers a failed sync or a startup that went wrong.
MAX_LINES = 1000

# Longest single message kept. `maxlen` bounds the *number* of entries, not
# their size, so one runaway traceback (a giant HTML dump rendered through
# repr(), a recursive cause chain) would otherwise sit in memory in full and
# be shipped to the browser on every read.
MAX_MESSAGE_CHARS = 8000

# Every app.config attribute that holds a credential. Read at read time so the
# tests (and a future config reload) can change one without rebuilding state.
_SECRET_ATTRS = (
    "STEAM_API_KEY",
    "RA_API_KEY",
    "XBOX_REFRESH_TOKEN",
    "SGDB_API_KEY",
    "IGDB_CLIENT_ID",
    "IGDB_CLIENT_SECRET",
    "GOG_CLIENT_SECRET",
    "WARGAMING_APP_ID",
    "EXOPHASE_PLAYER_ID",
    "EXOPHASE_REMEMBERME",
    "EXOPHASE_XF_USER",
    "EXOPHASE_ACCESS_TOKEN",
    "GOOGLE_SEARCH_API_KEY",
    "ADMIN_PASSWORD",
)

# Shortest value worth scrubbing by exact match. A two-character "secret"
# would match inside ordinary words and shred every line; no real API key,
# token or password is that short.
_MIN_SECRET_LEN = 6

# Field-shaped secrets in free text — "password=hunter2", "token: abc",
# '"npsso":"..."', "client_secret=..." — the shapes a request/response dump or
# an upstream error message produces. The value is replaced, the field kept, so
# a line stays readable ("login failed: password=***").
_FIELD_NAMES = (
    r"password|passwd|pwd|secret|client[_-]?secret"
    r"|access[_-]?token|refresh[_-]?token|token"
    r"|npsso|api[_-]?key|apikey|remember[_-]?me|rememberme"
    r"|ticket|cookie|session|authorization"
)
_FIELD_RE = re.compile(
    rf"(?i)\b((?:{_FIELD_NAMES})\"?\s*[:=]\s*\"?)[^\s,;&\"'}}\]]+"
)
# "Authorization: Bearer eyJ..." — the scheme carries no field name.
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{6,}")
# Credentials embedded in a URL: scheme://user:password@host.
_URL_CRED_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@]+):[^/\s@]+@")


def _secret_values() -> list[str]:
    """Configured secret values worth scrubbing, longest first.

    Longest first matters: when one secret is a substring of another, the
    shorter one must not be replaced first and leave a recognisable fragment.
    """
    from app import config

    values = [getattr(config, name, "") or "" for name in _SECRET_ATTRS]
    try:
        values.append(urllib.parse.urlsplit(config.DATABASE_URL or "").password or "")
    except ValueError:
        # A malformed DSN must not break log reading; the generic URL rule
        # below still covers the common shape.
        pass
    return sorted(
        {v for v in values if len(v) >= _MIN_SECRET_LEN}, key=len, reverse=True
    )


def redact(line: str) -> str:
    """Scrub configured secrets and field-shaped secrets out of one line."""
    return _redact_with(line, _secret_values())


def _redact_with(line: str, secrets: list[str]) -> str:
    """redact() with the secret list already resolved (one snapshot per read)."""
    if not line:
        return line
    for value in secrets:
        if value in line:
            line = line.replace(value, "***")
    # Bearer first: the field rule would otherwise consume the scheme and
    # leave the token itself in place ("Authorization: *** eyJhbGci...").
    line = _BEARER_RE.sub(r"\1***", line)
    line = _FIELD_RE.sub(r"\1***", line)
    return _URL_CRED_RE.sub(r"\1\2:***@", line)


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
            # any attached exc_info, which is the part worth reading.
            message = self.format(record)
            if len(message) > MAX_MESSAGE_CHARS:
                message = message[:MAX_MESSAGE_CHARS] + "\n… (truncated)"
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
        return [
            {
                "time": e["time"],
                "level": e["level"],
                "logger": e["logger"],
                "message": _redact_with(e["message"], secrets),
            }
            for e in snapshot
        ]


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
