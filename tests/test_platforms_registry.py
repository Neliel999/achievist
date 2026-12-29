"""
Sanity checks on the platform registry and each platform's connect schema.

These exist because the frontend's ConnectModal renders CONNECT_FIELDS
generically — a malformed schema on a new platform would silently break the
Accounts UI rather than raising an error, so we check the contract here.
"""

import pytest

from app.platforms import PLATFORMS
from app.platforms.base import SYNC_MAINTENANCE_ACTIONS, KnownSyncState, Platform

ALLOWED_FIELD_TYPES = {"text", "password", "select"}


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_key_matches_registry_key(key, cls):
    assert cls.KEY == key, f"{cls.__name__}.KEY ({cls.KEY!r}) must match its registry key ({key!r})"


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_declares_a_label(key, cls):
    assert cls.LABEL, f"{cls.__name__} must set a non-empty LABEL"


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_is_a_platform_subclass_with_fetch(key, cls):
    assert issubclass(cls, Platform)
    # the base fetch() raises NotImplementedError — the registry gate must
    # catch a platform that never overrode it, not pass via the inherited stub
    assert cls.fetch is not Platform.fetch


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_sync_maintenance_actions_are_known(key, cls):
    unknown = set(cls.SYNC_MAINTENANCE) - SYNC_MAINTENANCE_ACTIONS
    assert not unknown, (
        f"{cls.__name__}.SYNC_MAINTENANCE has unknown action(s) {sorted(unknown)}; "
        f"known actions: {sorted(SYNC_MAINTENANCE_ACTIONS)}"
    )


def test_platform_sync_maintenance_validation_rejects_unknown_action():
    # The registry build runs validate_platform_maintenance(PLATFORMS) at
    # import time: a declaration typo must be a boot failure, not a per-account
    # sync error.
    from app.platforms import validate_platform_maintenance

    class _BadPlatform(Platform):
        KEY = "bad"
        LABEL = "Bad"
        SYNC_MAINTENANCE = ("not_a_real_action",)

    with pytest.raises(RuntimeError, match="not_a_real_action"):
        validate_platform_maintenance({"bad": _BadPlatform})


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_known_state_is_a_known_sync_state(key, cls):
    # fetch() reads DB-known state off Platform.KNOWN_STATE's instance, so the
    # declaration must be a KnownSyncState subclass — build_fetch_known
    # instantiates it and fills its fields through EXTRA_READERS.
    assert isinstance(cls.KNOWN_STATE, type), (
        f"{cls.__name__}.KNOWN_STATE must be a KnownSyncState subclass, "
        f"got {cls.KNOWN_STATE!r}"
    )
    assert issubclass(cls.KNOWN_STATE, KnownSyncState), (
        f"{cls.__name__}.KNOWN_STATE ({cls.KNOWN_STATE.__name__}) must subclass KnownSyncState"
    )


def test_known_state_reader_validation_rejects_undeclared_field():
    # The registry build runs this at import time next to
    # validate_platform_maintenance: a KNOWN_STATE extra field without a
    # reader must be a boot failure, not an empty field during sync.
    from dataclasses import dataclass, field

    from app.db.repositories.sync import _validate_known_state_readers

    @dataclass
    class _UndeclaredState(KnownSyncState):
        not_a_real_extra: set = field(default_factory=set)

    class _BadPlatform(Platform):
        KEY = "bad"
        LABEL = "Bad"
        KNOWN_STATE = _UndeclaredState

    with pytest.raises(RuntimeError, match="not_a_real_extra"):
        _validate_known_state_readers({"bad": _BadPlatform})


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_connect_fields_are_well_formed(key, cls):
    # oauth platforms (device-code flow, e.g. Xbox) may have no form fields
    if cls.AUTH_TYPE == "oauth" and not cls.CONNECT_FIELDS:
        return
    for field in cls.CONNECT_FIELDS:
        assert "name" in field and field["name"], f"{key}: field missing 'name'"
        assert "label" in field and field["label"], f"{key}: field {field.get('name')} missing 'label'"
        assert field.get("type") in ALLOWED_FIELD_TYPES, (
            f"{key}: field {field['name']} has unsupported type {field.get('type')!r}"
        )
        if field["type"] == "select":
            assert field.get("options"), f"{key}: select field {field['name']} needs 'options'"


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_connect_schema_serializes(key, cls):
    schema = cls.connect_schema()
    assert schema["key"] == key
    assert schema["label"] == cls.LABEL
    assert schema["auth_type"] in ("form", "oauth")
    assert schema["fields"] == cls.CONNECT_FIELDS


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_declares_platform_specific_fact_attributes(key, cls):
    # Guide-site and IGDB-filter facts live on the Platform class (not in
    # side tables in other modules), so adding a platform only touches its
    # own module and the registry.
    assert hasattr(cls, "GUIDE_SITE"), f"{cls.__name__} must define GUIDE_SITE"
    assert cls.GUIDE_SITE is None or isinstance(cls.GUIDE_SITE, str)
    assert hasattr(cls, "IGDB_PLATFORM_IDS"), f"{cls.__name__} must define IGDB_PLATFORM_IDS"
    assert isinstance(cls.IGDB_PLATFORM_IDS, tuple)
    assert all(isinstance(pid, int) and not isinstance(pid, bool) for pid in cls.IGDB_PLATFORM_IDS)
