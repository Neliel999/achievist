"""
Contract tests for credential redaction in the connected-accounts API.

``GET /api/accounts`` serializes every stored account through
``_redact_account`` (app/routers/accounts.py), which masks exactly the
credential keys a platform *declares* as secret: ``CONNECT_FIELDS`` entries
with ``secret: true`` plus ``SECRET_CRED_KEYS`` (oauth platforms keep their
tokens in the account's credentials JSON instead of form fields).

Nothing in app/ verifies that a platform declares the keys it stores, so a new
platform that forgets a ``secret`` flag — or an oauth platform that forgets
``SECRET_CRED_KEYS`` — would return a live credential in clear. These tests pin
that declaration contract for every registered platform; the companion rules in
tests/test_platforms_registry.py cover the rest of the Platform ABC.

Everything here is DB-free: a fake account row is enough to exercise the
redaction helper, and the credential values are stubs.
"""

import copy
import inspect

import pytest

from app.platforms import PLATFORMS
from app.routers import accounts as accounts_router
from app.routers.accounts import _redact_account
from app.services import accounts as accounts_service

# The mask _redact_account writes, and the placeholder POST /api/accounts drops
# so that re-saving a redacted row keeps the stored secret. Cross-checked below.
MASK = "••••••"

# Serialized fields that are not credentials; redaction must pass them through.
PASSTHROUGH_FIELDS = (
    "id",
    "platform",
    "external_id",
    "display_name",
    "enabled",
    "status",
    "last_error",
    "last_synced_at",
)

OAUTH_PLATFORMS = {key: cls for key, cls in PLATFORMS.items() if cls.AUTH_TYPE == "oauth"}

# Literal expectation, NOT derived from the declarations under test: dropping
# `secret: true` from a field must fail here even though the masking test below
# recomputes its oracle from the same declaration.
EXPECTED_SECRET_KEYS = {
    "steam": {"api_key"},
    "retroachievements": {"api_key"},
    "guildwars2": {"api_key"},
    "wargaming": {"app_id"},
    "ea": {"exophase_access_token"},
    "ubisoft": {"exophase_access_token"},
    "googleplay": {"exophase_access_token"},
    "gog": {"access_token", "refresh_token"},
    "epic": set(),
    "roblox": set(),
    "psn": set(),  # NPSSO lives server-side in /data, not in account credentials
    "xbox": set(),  # token lives server-side in /data, not in account credentials
}


@pytest.mark.parametrize(
    "platform,platform_cls", list(PLATFORMS.items()), ids=list(PLATFORMS)
)
def test_declared_secret_keys_match_expectations(platform, platform_cls):
    """The declared-secret set is pinned to this literal table."""
    assert set(EXPECTED_SECRET_KEYS) == set(PLATFORMS), (
        "EXPECTED_SECRET_KEYS and PLATFORMS are out of sync — update both together"
    )
    assert declared_secret_keys(platform_cls) == EXPECTED_SECRET_KEYS[platform], (
        f"{platform}: declared secret keys changed — if the change is intentional, "
        "update EXPECTED_SECRET_KEYS in the same commit"
    )


def declared_secret_keys(platform_cls) -> set:
    """Credential keys a platform declares as secret, so the API masks them."""
    from_fields = {f["name"] for f in platform_cls.CONNECT_FIELDS if f.get("secret")}
    return from_fields | set(getattr(platform_cls, "SECRET_CRED_KEYS", ()) or ())


def stub_row(platform: str, credentials) -> dict:
    """A row shaped like the ones list_accounts() reads from the DB."""
    return {
        "id": 7,
        "platform": platform,
        "external_id": "stub-external-id",
        "display_name": "Stub Account",
        "enabled": True,
        "status": "ok",
        "last_error": None,
        "last_synced_at": None,
        "credentials": credentials,
    }


@pytest.mark.parametrize(
    "platform,platform_cls", list(PLATFORMS.items()), ids=list(PLATFORMS)
)
def test_only_declared_secret_keys_are_masked(platform, platform_cls):
    """Declared secrets are masked; every other stored key comes back verbatim."""
    declared = declared_secret_keys(platform_cls)
    stored = {field["name"]: "stub-value" for field in platform_cls.CONNECT_FIELDS}
    stored |= {key: "stub-value" for key in getattr(platform_cls, "SECRET_CRED_KEYS", ()) or ()}
    # What a platform whose new field is not declared as secret would store.
    stored["undeclared_extra"] = "stub-value"
    before = copy.deepcopy(stored)
    row = stub_row(platform, stored)

    redacted = _redact_account(row)

    assert set(redacted["credentials"]) == set(stored)
    for key, value in stored.items():
        if key in declared:
            assert redacted["credentials"][key] == MASK, (
                f"{platform}: '{key}' is declared secret, so GET /api/accounts "
                "must not return its stored value"
            )
        else:
            assert redacted["credentials"][key] == value, (
                f"{platform}: '{key}' is not a declared secret and must pass through "
                "unchanged (declare it with secret: true / SECRET_CRED_KEYS to mask it)"
            )
    for field in PASSTHROUGH_FIELDS:
        assert redacted[field] == row[field], f"{platform}: redaction dropped/changed '{field}'"
    assert row["credentials"] == before, "_redact_account must not mutate the stored row"


@pytest.mark.parametrize(
    "platform,platform_cls",
    [(key, cls) for key, cls in PLATFORMS.items() if declared_secret_keys(cls)],
    ids=[key for key, cls in PLATFORMS.items() if declared_secret_keys(cls)],
)
def test_unset_secret_values_are_not_masked(platform, platform_cls):
    """An empty secret stays empty, so the UI can tell 'unset' from 'hidden'."""
    stored = {key: "" for key in declared_secret_keys(platform_cls)}

    redacted = _redact_account(stub_row(platform, stored))

    assert redacted["credentials"] == stored


@pytest.mark.parametrize(
    "platform,platform_cls", list(PLATFORMS.items()), ids=list(PLATFORMS)
)
def test_missing_credentials_serialize_as_an_empty_mapping(platform, platform_cls):
    """Rows with no stored credentials (NULL) must not break GET /api/accounts."""
    redacted = _redact_account(stub_row(platform, None))

    assert redacted["credentials"] == {}


@pytest.mark.parametrize(
    "platform,platform_cls", list(PLATFORMS.items()), ids=list(PLATFORMS)
)
def test_password_fields_are_declared_secret(platform, platform_cls):
    """A password input is a credential: forgetting secret: true would leak it."""
    for field in platform_cls.CONNECT_FIELDS:
        if field.get("type") == "password":
            assert field.get("secret") is True, (
                f"{platform}: field '{field['name']}' is a password input but is not "
                "declared secret: true, so its stored value would be returned in clear"
            )


def test_the_masking_rule_is_not_vacuous():
    """Guard: if no platform declared a secret, the masking test would no-op."""
    assert [key for key, cls in PLATFORMS.items() if declared_secret_keys(cls)], (
        "no platform declares a secret credential key — the redaction contract in "
        "test_only_declared_secret_keys_are_masked is not exercising anything"
    )


def _fetch_reads_account_credentials(platform_cls) -> bool:
    """Whether the platform's own fetch code touches the account credentials JSON."""
    source = inspect.getsource(platform_cls.fetch)
    return "credentials" in source or ".cred(" in source


@pytest.mark.parametrize(
    "platform,platform_cls", list(OAUTH_PLATFORMS.items()), ids=list(OAUTH_PLATFORMS)
)
def test_oauth_platforms_declare_the_tokens_they_store(platform, platform_cls):
    """An oauth platform that keeps tokens in the account row must mask them."""
    if not _fetch_reads_account_credentials(platform_cls):
        # Credentials live outside the account row (Xbox: server-side refresh
        # token in app/platforms/xbox_auth.py / XBOX_REFRESH_TOKEN), so there is no
        # per-account secret to declare.
        return
    assert declared_secret_keys(platform_cls), (
        f"{platform}: this oauth platform reads the account's credentials JSON, so it "
        "must declare the keys it stores in SECRET_CRED_KEYS — otherwise "
        "GET /api/accounts returns those tokens in clear"
    )


def test_the_oauth_rule_is_not_vacuous():
    """Guard the check above: at least one oauth platform must exercise it."""
    assert OAUTH_PLATFORMS, "expected oauth platforms in PLATFORMS (gog, xbox)"
    assert any(
        _fetch_reads_account_credentials(cls) for cls in OAUTH_PLATFORMS.values()
    ), (
        "no oauth platform's fetch reads account credentials any more — the rule in "
        "test_oauth_platforms_declare_the_tokens_they_store is silently a no-op, "
        "so update it to match how oauth tokens are stored"
    )


def test_mask_is_the_placeholder_the_connect_route_drops():
    """
    Redaction and the connect route must agree on the placeholder.

    POST /api/accounts drops the masked placeholder so that re-saving an
    unchanged account keeps its stored secret; if the mask changed on only one
    side, saving from the UI would overwrite live credentials with the mask.
    """
    source = inspect.getsource(accounts_service.connect_account)

    assert MASK in source, (
        f"connect_account must drop the mask {MASK!r} that _redact_account writes, "
        "otherwise re-saving a redacted account overwrites the stored secret"
    )
