import hashlib
import hmac
import logging
import os
import secrets
import tempfile

from pathlib import Path

from app import config

log = logging.getLogger(__name__)

# Stdlib PBKDF2 rather than adding bcrypt/argon2 as a new dependency — this
# is a self-hosted single-family app, not a public-facing service handling
# large numbers of accounts, so the extra dependency isn't worth it.
_ITERATIONS = 260_000
_ALGO = "sha256"

SESSION_COOKIE = "achievist_session"
SESSION_TTL_DAYS = 30


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(_ALGO, password.encode(), bytes.fromhex(salt), _ITERATIONS)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest_hex = stored.split("$", 1)
    except ValueError:
        return False
    expected = hashlib.pbkdf2_hmac(_ALGO, password.encode(), bytes.fromhex(salt), _ITERATIONS)
    return hmac.compare_digest(expected.hex(), digest_hex)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def write_secret_file(path, value: str) -> None:
    """Persist a credential (refresh token, session ticket) to disk so the file
    is never group/world-readable — not even for the instant between write and
    chmod. mkstemp creates the temp file at 0600 and os.replace installs it
    atomically, so the credential never sits at the default 0644 and a crash
    mid-write cannot leave a truncated file behind."""
    path = os.fspath(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".secret-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(value)
        os.replace(tmp, path)  # destination gets the temp file's 0600 inode
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def restrict_secret_file(path) -> None:
    """Best-effort tighten of a credential file left looser by an older build.
    Never raises — a read-only mount must not break sign-in."""
    try:
        os.chmod(os.fspath(path), 0o600)
    except OSError as e:
        log.warning("Could not set 0600 permissions on %s: %s", path, e)


def read_secret_file(path) -> str | None:
    """Read a credential file: stripped contents, or None when it doesn't exist.

    The single load path for the platform secret files (refresh tokens) —
    a file left group/world-readable by an older build is tightened to 0600
    on read, best-effort so a read-only data dir must not turn "not signed
    in yet" into an error.
    """
    try:
        value = Path(path).read_text().strip() or None
    except FileNotFoundError:
        return None
    restrict_secret_file(path)
    return value


def save_secret_file(path, value: str) -> None:
    """Persist a credential file, creating its parent dir; warn (never raise)
    on failure so a read-only data dir cannot break the sign-in that called it."""
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        write_secret_file(path, value)
    except Exception as e:
        log.warning("Could not persist a secret to %s: %s", path, e)


# The generated admin password for the legacy single-user migration
# (app.db.migrate_single_user_to_admin) is handed over the same way the
# platform tokens are: as a 0600 file in the container's state dir (like
# _TOKEN_FILE in app/platforms/xbox_auth.py / app/platforms/psn_auth.py).
# Never in a log line — journald/docker logs are readable by anyone with host
# access and get pasted into bug reports verbatim.
ADMIN_PASSWORD_FILE = Path(config.DATA_DIR) / "admin_initial_password.txt"


def admin_password_file_loader() -> list[str]:
    """The generated admin password, if its 0600 file still exists, as a scrub
    target: the value must never reach a log line that leaves the process."""
    try:
        return [ADMIN_PASSWORD_FILE.read_text().strip()]
    except OSError:
        return []


def write_admin_password_file(password: str) -> bool:
    """Write the generated admin password 0600. False if that failed.

    0600 before the first byte: O_CREAT's mode only applies to a file this
    call creates, and an existing wider-mode file must not hold the plaintext
    even momentarily, so the descriptor is fchmod'ed before the write.
    O_NOFOLLOW refuses a symlink planted at the path (the open fails with
    ELOOP) rather than following it to somewhere we cannot chmod.
    """
    try:
        ADMIN_PASSWORD_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(
            ADMIN_PASSWORD_FILE,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
            0o600,
        )
        try:
            os.fchmod(fd, 0o600)  # the mode that matters, before any write
            handle = os.fdopen(fd, "w", encoding="utf-8")
        except OSError:
            os.close(fd)
            raise
        with handle:
            handle.write(password + "\n")
        # Belt and braces: fchmod above is what guarantees the pre-write mode,
        # this re-asserts it on the path (and would catch a replacement).
        os.chmod(ADMIN_PASSWORD_FILE, 0o600)
        return True
    except OSError as e:
        log.error(
            "Could not write the generated admin password to %s: %s",
            ADMIN_PASSWORD_FILE, e,
        )
        return False


def announce_admin_migration(*, password_from_env: bool, generated: str | None = None) -> None:
    """Tell the operator an admin account was created — never with the password."""
    log.warning("=" * 60)
    log.warning("Migrated existing data to a new admin account (username: admin).")
    if password_from_env:
        log.warning("Password: the value of ADMIN_PASSWORD from the environment.")
    elif generated and (ADMIN_PASSWORD_FILE.exists() or write_admin_password_file(generated)):
        # The migration already delivered it via the deliver_password callback;
        # the write here is only a fallback for callers that passed none.
        log.warning(
            "Password written to %s (permissions 0600) — delete it after "
            "changing the password.", ADMIN_PASSWORD_FILE,
        )
    else:
        log.warning(
            "No password was logged, and it could not be written to %s. Set "
            "ADMIN_PASSWORD and restart, or reset the admin password in the database.",
            ADMIN_PASSWORD_FILE,
        )
    log.warning("Log in and change this password from Account Settings.")
    log.warning("=" * 60)


# A real hash of a value nobody can log in with, so a login attempt for an
# unknown username can still pay the same PBKDF2 cost as a real one. Without
# it, "no such user" returns in microseconds while a wrong password takes
# ~100ms, which tells an attacker exactly which accounts exist.
DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def request_is_https(request) -> bool:
    """
    Whether this request reached the user over https.

    X-Forwarded-Proto is checked first and on purpose. uvicorn runs without
    --proxy-headers here, so behind a TLS-terminating reverse proxy the app
    only ever sees http on the socket and request.url.scheme would always say
    "http" — auto-detection would then never enable Secure on exactly the
    deployments that need it.

    The header is client-controllable in principle, but the only thing it can
    influence is whether a cookie gets a stricter flag, and a proxy that
    terminates TLS overwrites it anyway.
    """
    forwarded = request.headers.get("x-forwarded-proto", "")
    if forwarded:
        # A chain of proxies appends, e.g. "https, http" — the first entry is
        # the one the browser actually spoke.
        return forwarded.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def cookie_secure(request) -> bool:
    """Resolve config.COOKIE_SECURE against this request."""
    if config.COOKIE_SECURE == "true":
        return True
    if config.COOKIE_SECURE == "false":
        return False
    return request_is_https(request)
