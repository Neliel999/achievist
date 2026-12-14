"""Encryption at rest for linked-account credentials.

``linked_accounts.credentials`` holds live platform secrets — API keys, OAuth
refresh tokens, Exophase session tokens. Storing them in the clear means any
database dump (a backup, a ``pg_dump`` from the Maintenance page, a volume
snapshot) hands them out. With a key configured, this module seals them with
Fernet into an ``enc:v1:<token>`` envelope; the DB choke points in
``app/db/accounts.py`` seal on write and open on read, so every caller above
the DB layer still sees a plain ``dict``.

Keys, most preferred first:

* ``CREDENTIALS_KEY_FILE`` — path to a file holding the key. Preferred: a file
  on a mounted volume never shows up in ``docker inspect``, ``ps``, or a
  process listing, and can be permissioned on its own.
* ``CREDENTIALS_ENCRYPTION_KEY`` — the key inline, for deployments that have
  nowhere to mount a file.
* ``CREDENTIALS_ENCRYPTION_KEY_PREV`` — the key used before a rotation,
  honoured for **decryption only**, so rotating doesn't strand the rows
  written under the old key.

A key is the 32-byte urlsafe-base64 string ``Fernet.generate_key()`` emits;
generate one with::

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

With no key configured the module degrades to exactly the historical
behaviour — values pass through in the clear — and logs a loud warning once
per process. Refusing to start would take a *working* install down over a
setting that never existed before, and lock the operator out of the very UI
they would use to fix it.
"""

import json
import logging

from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app import config

log = logging.getLogger(__name__)

# Envelope marker. 'v1' is the format, not the key: it lets a future scheme be
# recognised (and migrated) instead of being mistaken for garbage ciphertext.
PREFIX = "enc:v1:"

# The configured keys, resolved by configure() at import and re-resolved by
# tests. _current seals and opens, _previous only opens.
_current: Fernet | None = None
_previous: Fernet | None = None

_warned_unencrypted = False


class DecryptionError(RuntimeError):
    """Stored credentials are ciphertext this process has no key for."""


def _parse_key(raw: str | None, source: str) -> Fernet | None:
    """Build a Fernet from key material, or None when it is absent/invalid.

    A bad key is a misconfiguration, not a reason to crash: log it and carry on
    so the operator can still reach the UI and fix it.
    """
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return Fernet(raw.encode())
    except (TypeError, ValueError) as exc:
        log.error("%s is not a valid Fernet key (%s) — ignoring it", source, exc)
        return None


def _key_from_file(path: str) -> str | None:
    try:
        st = Path(path).stat()
        if st.st_mode & 0o077:
            log.warning(
                "CREDENTIALS_KEY_FILE=%s is group/world-readable (mode %o) — chmod 600 it",
                path, st.st_mode & 0o777,
            )
        raw = Path(path).read_text(encoding="utf-8").strip()
    except OSError as exc:
        log.error(
            "CREDENTIALS_KEY_FILE=%s could not be read (%s) — falling back to "
            "CREDENTIALS_ENCRYPTION_KEY", path, exc,
        )
        return None
    if not raw:
        log.error("CREDENTIALS_KEY_FILE=%s is empty", path)
        return None
    return raw


def _configured_key() -> tuple[str | None, str]:
    """The current key material and where it came from, file first."""
    path = (config.CREDENTIALS_KEY_FILE or "").strip()
    if path:
        raw = _key_from_file(path)
        if raw:
            return raw, f"CREDENTIALS_KEY_FILE ({path})"
    return (config.CREDENTIALS_ENCRYPTION_KEY or "").strip() or None, "CREDENTIALS_ENCRYPTION_KEY"


def configure() -> bool:
    """(Re)read the key configuration; True when credentials can be sealed."""
    global _current, _previous
    raw, source = _configured_key()
    _current = _parse_key(raw, source)
    _previous = _parse_key(config.CREDENTIALS_ENCRYPTION_KEY_PREV, "CREDENTIALS_ENCRYPTION_KEY_PREV")
    if _current is None:
        _warn_unencrypted()
        _previous = None
    return _current is not None


def is_enabled() -> bool:
    """Whether a key is configured, so callers can skip pointless work."""
    return _current is not None


def _warn_unencrypted() -> None:
    """Say it once, loudly: the operator cannot fix what they never hear about."""
    global _warned_unencrypted
    if _warned_unencrypted:
        return
    _warned_unencrypted = True
    log.warning("=" * 70)
    log.warning("credentials stored UNENCRYPTED; set CREDENTIALS_KEY_FILE")
    log.warning("  (or CREDENTIALS_ENCRYPTION_KEY) to encrypt the credentials of")
    log.warning("  every connected account at rest. Existing rows are encrypted")
    log.warning("  automatically on the next start once a key is set.")
    log.warning("=" * 70)


def encrypt_credentials(credentials: dict | None) -> str | dict | None:
    """Seal a credentials mapping for storage, or pass it through without a key.

    The return value goes into the JSONB column as-is, which is why the
    no-key case returns the mapping unchanged: a database without a key keeps
    storing plain JSON objects exactly as it did before this module existed.
    """
    if credentials is None or _current is None:
        return credentials
    payload = json.dumps(credentials, sort_keys=True).encode()
    return PREFIX + _current.encrypt(payload).decode()


def decrypt_credentials(value):
    """Open a stored credentials value.

    Anything that is not an ``enc:v1:`` envelope — a plain ``dict`` from a
    database that predates encryption, ``None`` for an account with no
    credentials — is returned unchanged, so legacy rows keep working without a
    migration having to have run first.
    """
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value

    token = value[len(PREFIX):].encode()
    # Current key first: that is every row on a healthy deployment. PREV is the
    # one rotation in flight, where rows written before it are still the old key.
    for fernet in (_current, _previous):
        if fernet is None:
            continue
        try:
            plaintext = fernet.decrypt(token)
        except InvalidToken:
            continue
        try:
            decoded = json.loads(plaintext)
        except json.JSONDecodeError as exc:
            raise DecryptionError(
                f"decrypted credentials are not valid JSON ({exc}) — the stored "
                "value was written by something other than encrypt_credentials"
            ) from exc
        if not isinstance(decoded, dict):
            # Callers (_redact_account, Platform.cred, every platform sync) assume
            # a dict; a sealed non-object legacy row must fail loudly, not crash.
            raise DecryptionError(
                "decrypted credentials are not a JSON object — refusing to hand a "
                "non-dict to credential consumers"
            )
        return decoded

    # Fail loudly rather than handing ciphertext to callers as if it were a
    # credentials dict: a masked-credentials bug is bad, a silent one is worse.
    raise DecryptionError(
        "stored credentials cannot be decrypted with the configured key; set "
        "CREDENTIALS_ENCRYPTION_KEY_PREV to the key that wrote them"
    )


# Resolve the keys now, so a missing one is reported at startup rather than on
# the first account connect.
configure()
