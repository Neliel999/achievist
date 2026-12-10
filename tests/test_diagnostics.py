"""GET /api/diagnostics and /api/diagnostics/logs.

Three properties matter here, and each has its own test below: the routes are
admin-only, the buffer is bounded, and no configured secret can come back out
of the endpoint — including one that was logged by mistake, which is exactly
the case the endpoint exists for (a copy-paste bug report).
"""

import logging

import httpx
import pytest

from app import auth, config, logbuf
from app.db.users import create_user
from app.main import app
from app.redact import PLACEHOLDER, scrub
from tests.conftest import requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(client, db_conn, username: str, *, is_admin: bool) -> None:
    await create_user(
        db_conn, username, auth.hash_password("stub-password-1"), is_admin=is_admin
    )
    await db_conn.commit()
    resp = await client.post(
        "/api/auth/login",
        json={"username": username, "password": "stub-password-1"},
    )
    assert resp.status_code == 200


# --- auth --------------------------------------------------------------------


async def test_diagnostics_requires_a_session(client):
    assert (await client.get("/api/diagnostics")).status_code == 401
    assert (await client.get("/api/diagnostics/logs")).status_code == 401


@requires_db
async def test_diagnostics_is_admin_only(db_conn, client):
    await _login(client, db_conn, "kid", is_admin=False)

    assert (await client.get("/api/diagnostics")).status_code == 403
    assert (await client.get("/api/diagnostics/logs")).status_code == 403


@requires_db
async def test_diagnostics_serves_an_admin(db_conn, client):
    await _login(client, db_conn, "parent", is_admin=True)

    info = await client.get("/api/diagnostics")
    assert info.status_code == 200
    body = info.json()
    assert set(body) >= {"version", "log_buffer_size", "log_buffer_capacity"}
    assert body["log_buffer_capacity"] == logbuf.MAX_LINES
    assert isinstance(body["log_buffer_size"], int)

    logs = await client.get("/api/diagnostics/logs")
    assert logs.status_code == 200
    payload = logs.json()
    assert isinstance(payload["lines"], list)
    for line in payload["lines"]:
        assert set(line) == {"time", "level", "logger", "message"}


# --- bounded -----------------------------------------------------------------


def test_ring_keeps_only_the_newest_lines():
    handler = logbuf.RingBufferHandler(maxlen=3)
    logger = logging.getLogger("tests.diagnostics.ring")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        for i in range(5):
            logger.info("line %d", i)
    finally:
        logger.removeHandler(handler)

    lines = handler.read()
    assert [line["message"] for line in lines] == ["line 2", "line 3", "line 4"]
    assert handler.size() == 3


def test_oversized_message_is_truncated():
    """maxlen bounds the number of entries, not their size: one runaway
    traceback must not sit in memory in full and be shipped on every read."""
    handler = logbuf.RingBufferHandler(maxlen=5)
    logger = logging.getLogger("tests.diagnostics.big")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        logger.info("x" * (logbuf.MAX_MESSAGE_CHARS * 2))
    finally:
        logger.removeHandler(handler)

    (line,) = handler.read()
    assert len(line["message"]) < logbuf.MAX_MESSAGE_CHARS + 40
    assert line["message"].endswith("… (truncated)")


def test_secret_straddling_the_truncation_point_does_not_survive(monkeypatch):
    """read() must scrub BEFORE cutting. A secret longer than the readable cap
    and positioned across the cut would otherwise ship as a fragment of itself
    — value-based replacement needs the whole value to recognise it, so the
    buffer has to keep more than the readable cap."""
    secret = "STUB-" + "s3cr3t" * 2500  # longer than MAX_MESSAGE_CHARS
    monkeypatch.setattr(config, "STEAM_API_KEY", secret)

    handler = logbuf.RingBufferHandler(maxlen=5)
    logger = logging.getLogger("tests.diagnostics.straddle")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        logger.info("%s%s", "a" * (logbuf.MAX_MESSAGE_CHARS - 100), secret)
    finally:
        logger.removeHandler(handler)

    (line,) = handler.read()
    assert secret not in line["message"]
    assert secret[:64] not in line["message"]
    assert PLACEHOLDER in line["message"]
    assert len(line["message"]) <= logbuf.MAX_MESSAGE_CHARS + 40


@requires_db
async def test_logs_honour_limit_and_level(db_conn, client):
    await _login(client, db_conn, "parent", is_admin=True)

    log = logging.getLogger("tests.diagnostics")
    log.info("diagnostics info probe")
    log.warning("diagnostics warning probe")

    limited = await client.get("/api/diagnostics/logs?limit=1")
    assert limited.status_code == 200
    assert limited.json()["count"] == 1

    warnings_only = await client.get("/api/diagnostics/logs?level=WARNING&limit=1000")
    messages = [line["message"] for line in warnings_only.json()["lines"]]
    assert "diagnostics warning probe" in messages
    assert "diagnostics info probe" not in messages

    bad = await client.get("/api/diagnostics/logs?level=NOPE")
    assert bad.status_code == 400


# --- redaction ---------------------------------------------------------------


def test_redact_scrubs_configured_secret_values(monkeypatch):
    monkeypatch.setattr(config, "STEAM_API_KEY", "fake-steam-key-123456")
    line = "steam sync failed for key fake-steam-key-123456 after 3 tries"
    assert logbuf.redact(line) == (
        "steam sync failed for key <redacted> after 3 tries"
    )


def test_every_configured_secret_attribute_is_covered():
    """GW2_API_KEY sat outside the value-based list and was therefore only
    reachable through the field-shaped rules."""
    assert "GW2_API_KEY" in logbuf._SECRET_ATTRS
    for name in logbuf._SECRET_ATTRS:
        assert hasattr(config, name), f"{name} is not an app.config attribute"


def test_redact_scrubs_field_shaped_secrets():
    line = (
        'POST /login password=hunter2 token: abcdef npsso=zzz111 '
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9 "
        "psql postgresql://pantheon:s3cretpw@db:5432/pantheon"
    )
    out = logbuf.redact(line)
    for leaked in ("hunter2", "abcdef", "zzz111", "eyJhbGciOiJIUzI1NiJ9", "s3cretpw"):
        assert leaked not in out
    assert out.count("<redacted>") >= 4


def test_bare_key_query_param_is_scrubbed_like_sync_does():
    """Steam sends its API key as a bare ?key= — a name the log buffer's own
    list never had. The scrubber is shared with app/sync.py now, so the log
    endpoint must redact the same shape, with the same placeholder."""
    stub_key = "STUBSTEAMKEY0123456789"  # never a real key
    line = (
        "Client error '401 Unauthorized' for url "
        f"'https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={stub_key}&steamid=76561198000000000'"
    )

    out = logbuf.redact(line)

    assert stub_key not in out
    assert f"key={PLACEHOLDER}" in out
    assert "steamid=76561198000000000" in out
    # One placeholder everywhere: the log endpoint and sync agree.
    assert scrub(line, stub_key) == scrub(line) == out


def test_plain_words_containing_a_keyword_are_not_redacted():
    """The shared scrubber must keep sync's guarantee: "monkey=" is not a
    "key=" param, and "code" is not a credential."""
    for line in ("monkey=banana", "the code is 42"):
        assert logbuf.redact(line) == line


def test_prefixed_credential_params_keep_sync_coverage():
    """Sync's old pattern also caught one-prefix names (`site_key=`); the union
    keeps that. The prefix must end in a separator, which is what still keeps
    "monkey=" out."""
    out = logbuf.redact("https://example.invalid/x?site_key=STUBVALUE123&ok=1")
    assert "STUBVALUE123" not in out
    assert "site_key=<redacted>" in out
    assert "ok=1" in out


@requires_db
async def test_planted_secret_is_redacted_in_the_response(db_conn, client, monkeypatch):
    """The finding, end to end: a secret that ends up in a log line must not
    reach the browser — the buffer holds it, the endpoint scrubs it."""
    await _login(client, db_conn, "parent", is_admin=True)

    planted = "stub-steam-key-planted-9f1c"  # never a real key
    monkeypatch.setattr(config, "STEAM_API_KEY", planted)
    logging.getLogger("tests.diagnostics.leak").warning(
        "Steam sync failed with key %s", planted
    )

    resp = await client.get("/api/diagnostics/logs?limit=1000")
    assert resp.status_code == 200
    assert planted not in resp.text
    assert f"Steam sync failed with key {PLACEHOLDER}" in resp.text


@requires_db
async def test_planted_database_password_is_redacted(db_conn, client, monkeypatch):
    await _login(client, db_conn, "parent", is_admin=True)

    # Patched after login: the pool is already built from the real DSN.
    planted = "stub-db-password-4b8e"
    monkeypatch.setattr(
        config, "DATABASE_URL", f"postgresql://pantheon:{planted}@db:5432/pantheon"
    )
    logging.getLogger("tests.diagnostics.db").warning(
        "db unreachable: %s", config.DATABASE_URL
    )

    resp = await client.get("/api/diagnostics/logs?limit=1000")
    assert resp.status_code == 200
    assert planted not in resp.text
