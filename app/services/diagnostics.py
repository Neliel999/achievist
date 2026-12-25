"""Diagnostics-log service: reads the in-memory ring buffer and scrubs it.

The admin route in app/routers/diagnostics.py parses the query parameters and
delegates here. Every stored account credential is added to logbuf.read()'s
scrub list by value, so a secret that reaches a log line without a
recognizable field name still never leaves the server.
"""

from app import logbuf
from app.db.repositories import accounts as accounts_db
from app.db import get_pool
from app.services import ServiceError


async def get_logs(limit: int = 200, level: str | None = None) -> dict:
    """The last `limit` buffered log lines, oldest first, secrets scrubbed."""
    pool = await get_pool()
    async with pool.connection() as conn:
        accounts = await accounts_db.list_all_accounts(conn)
    extra_secrets = [
        value
        for row in accounts
        for value in (row.get("credentials") or {}).values()
        if isinstance(value, str)
    ]
    try:
        lines = logbuf.read(level=level, limit=limit, extra_secrets=extra_secrets)
    except ValueError as e:
        # Only the level parse raises ValueError; DB errors stay 500s.
        raise ServiceError(400, str(e)) from e
    return {
        "lines": lines,
        "count": len(lines),
        "buffer_size": logbuf.size(),
        "buffer_capacity": logbuf.MAX_LINES,
    }
