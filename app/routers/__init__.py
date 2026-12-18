"""Route modules split out of app/main.py, one module per route group.

Error convention (all routers): failures are reported with a real HTTP
status and the message in the standard FastAPI ``detail`` field — never as
HTTP 200 with a ``{"error": ...}`` body. Clients can rely on ``response.ok``
and read the message from ``detail``.

- 4xx for client/input errors and "not found" lookups (400 bad input, 404 no
  match, 409 request conflicts with current state, ...).
- 500 for server-side misconfiguration (missing dependency, unset
  credentials the operator must provide).
- 502 for upstream platform failures (a third-party API/scrape call failed).
"""
