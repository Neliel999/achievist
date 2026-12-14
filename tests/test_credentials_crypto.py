"""
Encryption at rest for linked-account credentials (app/crypto.py).

Two layers are pinned here:

* the helper itself — seal/open round-trip, the legacy plaintext passthrough
  that keeps pre-encryption rows readable, key rotation via
  ``CREDENTIALS_ENCRYPTION_KEY_PREV``, key-file precedence, and the degraded
  no-key mode that must warn but never break startup;
* the DB choke points (app/db/accounts.py) and the one-off migration
  (app/db/repair.py): what actually lands in the ``credentials`` column, what
  comes back out of every read path, and that a second migration run is a
  no-op rather than a double-encryption.

Keys are generated at runtime — ``Fernet.generate_key()`` per test — so no key
material is ever committed. The DB-backed half needs Postgres (requires_db)
and builds its own rows, so it does not depend on the rest of the suite.
"""

import json
import logging

import pytest

from cryptography.fernet import Fernet, InvalidToken
from psycopg.types.json import Jsonb

from app import config, crypto
from app.db import _fetchrow
from app.db.accounts import (
    get_account,
    get_account_by_key,
    list_accounts,
    list_all_accounts,
    set_account_credentials,
    upsert_account,
)
from app.db.repair import encrypt_plaintext_credentials
from app.db.users import create_user
from app.routers.accounts import _redact_account
from tests.conftest import requires_db

# The mask _redact_account writes (see tests/test_credential_redaction.py).
MASK = "••••••"


# ── helpers ──────────────────────────────────────────────────────────────────

def new_key() -> str:
    """A throwaway Fernet key, generated per test — never a committed value."""
    return Fernet.generate_key().decode()


def install_key(monkeypatch, raw: str | None = None) -> str:
    """Point the module at a freshly generated key; return it for the oracle."""
    raw = raw or new_key()
    monkeypatch.setattr(crypto, "_current", Fernet(raw.encode()))
    return raw


def seal_with(raw: str, credentials: dict) -> str:
    """The envelope those credentials would have on disk under the given key."""
    return crypto.PREFIX + Fernet(raw.encode()).encrypt(
        json.dumps(credentials, sort_keys=True).encode()
    ).decode()


def open_with(raw: str, sealed: str) -> dict:
    """Decrypt an envelope with a specific key, bypassing the module."""
    assert sealed.startswith(crypto.PREFIX)
    token = sealed[len(crypto.PREFIX):].encode()
    return json.loads(Fernet(raw.encode()).decrypt(token))


@pytest.fixture(autouse=True)
def _no_key_by_default(monkeypatch):
    """Every test starts from the deployment default: no key configured."""
    monkeypatch.setattr(crypto, "_current", None)
    monkeypatch.setattr(crypto, "_previous", None)
    monkeypatch.setattr(config, "CREDENTIALS_KEY_FILE", "")
    monkeypatch.setattr(config, "CREDENTIALS_ENCRYPTION_KEY", "")
    monkeypatch.setattr(config, "CREDENTIALS_ENCRYPTION_KEY_PREV", "")


# ── the helper ───────────────────────────────────────────────────────────────

def test_roundtrip_seals_and_opens(monkeypatch):
    raw = install_key(monkeypatch)
    credentials = {"api_key": "stub-steam-key", "region": "eu"}

    sealed = crypto.encrypt_credentials(credentials)

    assert isinstance(sealed, str)
    assert sealed.startswith("enc:v1:")
    assert "stub-steam-key" not in sealed, "the ciphertext must not carry the secret"
    assert open_with(raw, sealed) == credentials
    assert crypto.decrypt_credentials(sealed) == credentials


def test_encryption_is_not_deterministic(monkeypatch):
    """Fernet embeds an IV + timestamp: the same secret twice must not compare equal."""
    install_key(monkeypatch)
    credentials = {"api_key": "stub"}

    assert crypto.encrypt_credentials(credentials) != crypto.encrypt_credentials(credentials)


def test_legacy_plaintext_dict_passes_through():
    """A row written before encryption existed is returned as-is, not re-interpreted."""
    stored = {"api_key": "stub-legacy"}

    assert crypto.decrypt_credentials(stored) is stored


@pytest.mark.parametrize("value", [None, "not-an-envelope", "", 42])
def test_non_envelope_values_pass_through(value):
    assert crypto.decrypt_credentials(value) is value


def test_wrong_key_raises_rather_than_leaking_ciphertext(monkeypatch):
    install_key(monkeypatch)
    sealed = crypto.encrypt_credentials({"api_key": "stub"})

    install_key(monkeypatch)  # a different key entirely

    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_credentials(sealed)


def test_previous_key_decrypts_rows_written_before_a_rotation(monkeypatch):
    old = install_key(monkeypatch)
    sealed = crypto.encrypt_credentials({"refresh_token": "stub-refresh"})

    # Rotation: a new current key, the old one kept for decrypt-only.
    new = install_key(monkeypatch)
    monkeypatch.setattr(crypto, "_previous", Fernet(old.encode()))

    assert crypto.decrypt_credentials(sealed) == {"refresh_token": "stub-refresh"}
    # And the current key is the one sealing now: it is not the old one.
    assert open_with(new, crypto.encrypt_credentials({"refresh_token": "stub"}))


def test_ciphertext_of_a_different_origin_is_reported(monkeypatch):
    """Valid-looking envelope, garbage payload — a loud error, not a dict of noise."""
    install_key(monkeypatch)

    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_credentials("enc:v1:obviously-not-a-fernet-token")


def test_no_key_means_passthrough_and_one_loud_warning(monkeypatch, caplog):
    monkeypatch.setattr(crypto, "_warned_unencrypted", False)

    with caplog.at_level(logging.WARNING, logger="app.crypto"):
        assert crypto.configure() is False
        assert crypto.configure() is False  # a second resolve must not repeat it

    assert crypto.is_enabled() is False
    assert crypto.encrypt_credentials({"api_key": "stub"}) == {"api_key": "stub"}

    warnings = [r.getMessage() for r in caplog.records if "UNENCRYPTED" in r.getMessage()]
    assert len(warnings) == 1, "the unencrypted warning must be said once, not per call"
    assert "set CREDENTIALS_KEY_FILE" in warnings[0]


def test_key_file_is_preferred_over_the_env_var(monkeypatch, tmp_path):
    file_key = new_key()
    env_key = new_key()
    key_path = tmp_path / "credentials.key"
    key_path.write_text(file_key + "\n", encoding="utf-8")
    monkeypatch.setattr(config, "CREDENTIALS_KEY_FILE", str(key_path))
    monkeypatch.setattr(config, "CREDENTIALS_ENCRYPTION_KEY", env_key)

    assert crypto.configure() is True

    # Proof of precedence: the file's key opens what the module just sealed,
    # and the env var's key does not.
    sealed = crypto.encrypt_credentials({"api_key": "stub"})
    assert open_with(file_key, sealed) == {"api_key": "stub"}
    with pytest.raises(InvalidToken):
        open_with(env_key, sealed)


def test_missing_key_file_falls_back_to_the_env_var(monkeypatch, tmp_path, caplog):
    env_key = new_key()
    monkeypatch.setattr(config, "CREDENTIALS_KEY_FILE", str(tmp_path / "absent.key"))
    monkeypatch.setattr(config, "CREDENTIALS_ENCRYPTION_KEY", env_key)

    with caplog.at_level(logging.ERROR, logger="app.crypto"):
        assert crypto.configure() is True

    assert any("could not be read" in r.getMessage() for r in caplog.records)
    assert open_with(env_key, crypto.encrypt_credentials({"api_key": "stub"})) == {"api_key": "stub"}


def test_an_invalid_key_is_reported_not_fatal(monkeypatch, caplog):
    """A typo'd key must not take the app down — it degrades to the warning."""
    monkeypatch.setattr(config, "CREDENTIALS_ENCRYPTION_KEY", "not-a-fernet-key")

    with caplog.at_level(logging.ERROR, logger="app.crypto"):
        assert crypto.configure() is False

    assert any("not a valid Fernet key" in r.getMessage() for r in caplog.records)
    assert crypto.encrypt_credentials({"api_key": "stub"}) == {"api_key": "stub"}


def test_a_previous_key_alone_does_not_enable_encryption(monkeypatch):
    """PREV is decrypt-only: without a current key there is nothing to seal with."""
    monkeypatch.setattr(config, "CREDENTIALS_ENCRYPTION_KEY_PREV", new_key())

    assert crypto.configure() is False
    assert crypto.is_enabled() is False


# ── DB choke points and the one-off migration ────────────────────────────────

@pytest.fixture
async def user_id(db_conn):
    user = await create_user(db_conn, "parent", "stub-password-hash")
    return user["id"]


async def stored_text(conn, account_id: int) -> dict:
    """The credentials column as Postgres stores it, bypassing every app helper."""
    row = await _fetchrow(
        conn,
        "SELECT credentials::text AS as_text, credentials #>> '{}' AS as_scalar "
        "FROM linked_accounts WHERE id = %s",
        account_id,
    )
    return row


async def insert_legacy_row(conn, user_id: int, platform: str, credentials: dict) -> int:
    """A row as a pre-encryption install wrote it: a plain JSON object."""
    row = await _fetchrow(
        conn,
        "INSERT INTO linked_accounts (user_id, platform, external_id, display_name, credentials) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
        user_id, platform, f"{platform}-legacy", platform, Jsonb(credentials),
    )
    return row["id"]


@requires_db
async def test_writes_are_sealed_and_reads_are_opened(db_conn, monkeypatch, user_id):
    raw = install_key(monkeypatch)
    credentials = {"api_key": "stub-steam-key"}

    account_id = await upsert_account(db_conn, user_id, "steam", "7656119", credentials)

    # On disk: an envelope, and the secret itself is nowhere in the row.
    stored = await stored_text(db_conn, account_id)
    assert stored["as_scalar"].startswith("enc:v1:"), (
        "a JSON string scalar reads back without quotes through #>> '{}' "
        "(credentials::text keeps them, so it cannot be used for this check)"
    )
    assert "stub-steam-key" not in stored["as_text"]
    assert open_with(raw, stored["as_scalar"]) == credentials

    # In memory: the plain dict every caller already expects.
    assert (await get_account(db_conn, account_id, user_id))["credentials"] == credentials


@requires_db
async def test_every_read_path_returns_plaintext(db_conn, monkeypatch, user_id):
    install_key(monkeypatch)
    credentials = {"api_key": "stub-steam-key"}
    account_id = await upsert_account(db_conn, user_id, "steam", "7656119", credentials)

    assert (await get_account(db_conn, account_id, user_id))["credentials"] == credentials
    assert (await get_account_by_key(db_conn, user_id, "steam", "7656119"))["credentials"] == credentials
    assert (await list_accounts(db_conn, user_id))[0]["credentials"] == credentials
    assert (await list_all_accounts(db_conn))[0]["credentials"] == credentials


@requires_db
async def test_rotated_credentials_are_sealed_too(db_conn, monkeypatch, user_id):
    install_key(monkeypatch)
    account_id = await upsert_account(db_conn, user_id, "gog", "gog-1", {"access_token": "stub-old"})

    await set_account_credentials(db_conn, account_id, {"access_token": "stub-new", "refresh_token": "stub-r"})

    stored = await stored_text(db_conn, account_id)
    assert stored["as_scalar"].startswith("enc:v1:")
    assert "stub-new" not in stored["as_text"]
    assert (await get_account(db_conn, account_id, user_id))["credentials"] == {
        "access_token": "stub-new", "refresh_token": "stub-r",
    }


@requires_db
async def test_legacy_plaintext_rows_stay_readable_before_the_migration(db_conn, monkeypatch, user_id):
    """No migration has to have run: an unsealed row still reads back as a dict."""
    install_key(monkeypatch)
    account_id = await insert_legacy_row(db_conn, user_id, "steam", {"api_key": "stub-legacy"})

    assert (await get_account(db_conn, account_id, user_id))["credentials"] == {"api_key": "stub-legacy"}


@requires_db
async def test_migration_seals_legacy_rows_exactly_once(db_conn, monkeypatch, user_id):
    raw = install_key(monkeypatch)
    legacy_id = await insert_legacy_row(db_conn, user_id, "steam", {"api_key": "stub-legacy"})
    sealed_id = await insert_legacy_row(db_conn, user_id, "gog", {"access_token": "stub-already"})
    # An already-sealed row (what this version writes) must be left alone.
    already = seal_with(raw, {"access_token": "stub-already"})
    await db_conn.execute(
        "UPDATE linked_accounts SET credentials = %s WHERE id = %s", (Jsonb(already), sealed_id),
    )

    assert await encrypt_plaintext_credentials(db_conn) == 1, "only the plaintext row is sealed"

    first = (await stored_text(db_conn, legacy_id))["as_scalar"]
    assert first.startswith("enc:v1:")
    assert (await stored_text(db_conn, sealed_id))["as_scalar"] == already, (
        "an already-sealed row must keep its exact envelope, not be encrypted again"
    )

    assert await encrypt_plaintext_credentials(db_conn) == 0, "a second boot must encrypt nothing"
    assert (await stored_text(db_conn, legacy_id))["as_scalar"] == first

    assert (await get_account(db_conn, legacy_id, user_id))["credentials"] == {"api_key": "stub-legacy"}


@requires_db
async def test_migration_is_skipped_without_a_key(db_conn, user_id):
    legacy_id = await insert_legacy_row(db_conn, user_id, "steam", {"api_key": "stub-legacy"})

    assert await encrypt_plaintext_credentials(db_conn) == 0

    stored = await stored_text(db_conn, legacy_id)
    assert stored["as_scalar"].startswith("{"), "no key: the row stays the plain object it was"


@requires_db
async def test_redaction_still_masks_a_decrypted_row(db_conn, monkeypatch, user_id):
    """The API layer sees plaintext and masks it, exactly as before encryption."""
    install_key(monkeypatch)
    account_id = await upsert_account(db_conn, user_id, "steam", "7656119",
                                      {"api_key": "stub-steam-key", "region": "eu"})

    row = await get_account(db_conn, account_id, user_id)
    redacted = _redact_account(row)

    assert redacted["credentials"] == {"api_key": MASK, "region": "eu"}
    assert "stub-steam-key" not in json.dumps(redacted)


def test_sealed_non_object_row_fails_loudly_not_with_attributeerror(monkeypatch):
    """A legacy row sealed as a non-dict must raise DecryptionError, never reach
    _redact_account/Platform.cred as a non-dict."""
    raw = install_key(monkeypatch)
    sealed_scalar = crypto.PREFIX + Fernet(raw.encode()).encrypt(b'"just-a-string"').decode()
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_credentials(sealed_scalar)


@requires_db
async def test_migration_skips_non_object_rows(db_conn, monkeypatch, user_id):
    """The backfill only seals JSON objects; a legacy scalar/array row is left
    untouched (and reads back via passthrough as before)."""
    install_key(monkeypatch)
    await create_user(db_conn, "cryptouser2", "stub-password")
    await db_conn.execute(
        "INSERT INTO linked_accounts (user_id, platform, external_id, credentials) "
        "VALUES ((SELECT id FROM users WHERE username='cryptouser2'), 'steam', 'stub-x', %s)",
        (Jsonb(["not", "an", "object"]),),
    )
    plain_id = await insert_legacy_row(db_conn, user_id, "steam", {"api_key": "stub-plain"})

    assert await encrypt_plaintext_credentials(db_conn) == 1, "only the object row is sealed"
    assert (await stored_text(db_conn, plain_id))["as_scalar"].startswith("enc:v1:")
