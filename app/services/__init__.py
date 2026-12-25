"""Service layer between the routers and the db package.

A router handler only parses the request, calls one service function and
returns its result (validated by the route's response model). Everything
else — opening the pool, orchestrating several queries, shaping rows into
the response — lives here, so handlers stay a few lines long and the logic
is unit-testable without HTTP (tests/test_services.py).

Services never write SQL: every statement lives in app.db (see the rule in
app/db/__init__.py), and services call its named functions. Domain errors
are raised as ServiceError; the router maps status_code/detail (and any
optional headers) onto an HTTPException.
"""


class ServiceError(Exception):
    """A domain error a service raises; routers map it to an HTTP response."""

    def __init__(self, status_code: int, detail: str, headers: dict | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers

