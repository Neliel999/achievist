"""
Sanity checks on the platform registry and each platform's connect schema.

These exist because the frontend's ConnectModal renders CONNECT_FIELDS
generically — a malformed schema on a new platform would silently break the
Accounts UI rather than raising an error, so we check the contract here.
"""

from dataclasses import dataclass, field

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
    # instantiates it through the writer registered for that class.
    assert isinstance(cls.KNOWN_STATE, type), (
        f"{cls.__name__}.KNOWN_STATE must be a KnownSyncState subclass, "
        f"got {cls.KNOWN_STATE!r}"
    )
    assert issubclass(cls.KNOWN_STATE, KnownSyncState), (
        f"{cls.__name__}.KNOWN_STATE ({cls.KNOWN_STATE.__name__}) must subclass KnownSyncState"
    )


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_known_state_has_a_writer(key, cls):
    # build_fetch_known resolves a writer by KNOWN_STATE type (no string
    # table), so every platform's declaration must map to a writer whose
    # STATE is exactly that class — the base class included.
    from app.db.repositories.known_state import writer_for

    assert writer_for(cls).STATE is cls.KNOWN_STATE


def test_writer_for_rejects_state_without_a_registered_writer():
    # The writer registry validates itself at import time: a platform that
    # declares a KNOWN_STATE subclass with no writer must fail loudly instead
    # of silently handing fetch() a state with unset extras.
    from dataclasses import dataclass, field

    from app.db.repositories.known_state import writer_for

    @dataclass
    class _UndeclaredState(KnownSyncState):
        not_a_real_extra: set = field(default_factory=set)

    class _BadPlatform(Platform):
        KEY = "bad"
        LABEL = "Bad"
        KNOWN_STATE = _UndeclaredState

    with pytest.raises(RuntimeError, match="_UndeclaredState"):
        writer_for(_BadPlatform)


# ── _validate_writers: the boot check behind the writer registry ─────────────
# Synthetic scaffolding only: the check reads STATE/FILLS off the writer and
# dataclasses.fields() off the state, so plain classes suffice for writers
# while states must be real dataclasses.


@dataclass
class _ExtraState(KnownSyncState):
    not_a_real_extra: set = field(default_factory=set)


class _ExtraPlatform(Platform):
    KEY = "extra"
    LABEL = "Extra"
    KNOWN_STATE = _ExtraState


class _FillingWriter:
    STATE = _ExtraState
    FILLS = ("not_a_real_extra",)


def test_validate_writers_rejects_state_with_no_writer():
    from app.db.repositories.known_state import _validate_writers

    with pytest.raises(RuntimeError, match="_ExtraState"):
        _validate_writers({"extra": _ExtraPlatform}, {})


def test_validate_writers_rejects_orphan_writer():
    from app.db.repositories.known_state import _validate_writers

    with pytest.raises(RuntimeError, match="orphan"):
        _validate_writers({}, {_ExtraState: _FillingWriter})


def test_validate_writers_rejects_under_filling_writer():
    from app.db.repositories.known_state import _validate_writers

    class _UnderFillingWriter:
        STATE = _ExtraState
        FILLS = ()

    with pytest.raises(RuntimeError, match="_ExtraState"):
        _validate_writers({"extra": _ExtraPlatform}, {_ExtraState: _UnderFillingWriter})


def test_validate_writers_rejects_fills_naming_a_non_field():
    from app.db.repositories.known_state import _validate_writers

    class _BogusFillsWriter:
        STATE = _ExtraState
        FILLS = ("not_a_field",)

    with pytest.raises(RuntimeError, match="not_a_field"):
        _validate_writers({"extra": _ExtraPlatform}, {_ExtraState: _BogusFillsWriter})


def test_validate_writers_rejects_state_mismatch():
    from app.db.repositories.known_state import _validate_writers

    class _WrongStateWriter:
        STATE = KnownSyncState
        FILLS = ("not_a_real_extra",)

    with pytest.raises(RuntimeError, match="STATE"):
        _validate_writers({"extra": _ExtraPlatform}, {_ExtraState: _WrongStateWriter})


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
