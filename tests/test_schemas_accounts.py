"""
Contract tests for the accounts/platforms response models
(app/schemas/accounts.py). DB-free, like the other model tests (#96).

The load-bearing details: exclude_unset keeps per-platform CONNECT_FIELDS
key sets exact (a model default would emit "required": false on platforms
that don't set it), and the xbox-dedup no-duplicates branch omits kept_games
instead of emitting null.
"""

from datetime import datetime, timezone

from app.schemas.accounts import (
    Account,
    ConnectAccountResponse,
    PlatformSchema,
    PsnServiceTicketResponse,
    ServiceStatus,
    XboxDedupGamesResponse,
    XboxDedupResponse,
)


def test_platform_schema_exclude_unset_keeps_field_keys_exact():
    schemas = [
        # steam-style: required + secret + help, no options
        {"key": "steam", "label": "Steam", "auth_type": "form", "fields": [
            {"name": "api_key", "label": "API Key", "type": "password", "required": True,
             "secret": True, "help": "Get one at ..."},
        ]},
        # wargaming-style select: options, no secret
        {"key": "wargaming", "label": "Wargaming", "auth_type": "form", "fields": [
            {"name": "region", "label": "Region", "type": "select", "required": True,
             "options": ["eu", "na", "asia"], "help": "Your server region."},
        ]},
    ]
    import pydantic
    models = pydantic.TypeAdapter(list[PlatformSchema]).validate_python(schemas)
    dumped = pydantic.TypeAdapter(list[PlatformSchema]).dump_python(models, mode="json", exclude_unset=True)
    # keys absent from the source dicts are not invented on the wire
    assert "secret" not in dumped[1]["fields"][0]
    assert "options" not in dumped[0]["fields"][0]
    assert dumped[0]["fields"][0]["secret"] is True
    assert dumped[1]["fields"][0]["options"] == ["eu", "na", "asia"]


def test_account_shape_and_masked_credentials():
    a = Account.model_validate({
        "id": 1, "platform": "steam", "external_id": "111", "display_name": "Steam User",
        "enabled": True, "status": "connected", "last_error": None,
        "last_synced_at": datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc),
        "credentials": {"api_key": "••••••", "username": "someone"},
    })
    assert set(a.model_dump()) == set(Account.model_fields)
    dumped = a.model_dump(mode="json")
    # DB datetime serializes with Z for UTC (same disclosed delta as #152+)
    assert dumped["last_synced_at"] == "2026-12-10T08:30:00Z"
    assert dumped["credentials"]["api_key"] == "••••••"
    # nullable columns stay None, never dropped, never 500
    a2 = Account.model_validate({
        "id": 2, "platform": "gog", "external_id": "42", "display_name": None,
        "enabled": None, "status": None, "last_error": "boom",
        "last_synced_at": None, "credentials": {},
    })
    assert a2.enabled is None and a2.last_synced_at is None
    # GOG stores token_expires_at as a JSON number — passes through unmasked
    # (not in SECRET_CRED_KEYS) and must not fail validation
    gog = Account.model_validate({
        "id": 3, "platform": "gog", "external_id": "42", "display_name": "GogUser",
        "enabled": True, "status": "connected", "last_error": None,
        "last_synced_at": None,
        "credentials": {"access_token": "x", "refresh_token": "y", "token_expires_at": 1767000000},
    })
    dumped_gog = gog.model_dump(mode="json")
    assert dumped_gog["credentials"]["token_expires_at"] == 1767000000
    assert isinstance(dumped_gog["credentials"]["token_expires_at"], int)


def test_xbox_dedup_two_branches():
    none_left = XboxDedupResponse.model_validate({"status": "ok", "removed": 0, "kept": "xuid-1"})
    assert none_left.model_dump(exclude_unset=True) == {"status": "ok", "removed": 0, "kept": "xuid-1"}
    merged = XboxDedupResponse.model_validate({
        "status": "ok", "kept": "xuid-1", "kept_games": 42, "removed": ["xuid-2", "xuid-3"],
    })
    dumped = merged.model_dump(exclude_unset=True)
    assert set(dumped) == {"status", "kept", "kept_games", "removed"}
    assert dumped["removed"] == ["xuid-2", "xuid-3"]


def test_misc_responses():
    assert ConnectAccountResponse(status="connected", id=7).id == 7
    assert ServiceStatus(signed_in=False).signed_in is False
    t = PsnServiceTicketResponse(status="ok", message="PlayStation session saved. ...")
    assert t.model_dump()["status"] == "ok"
    g = XboxDedupGamesResponse.model_validate({
        "status": "ok",
        "merged": [{"name": "Halo 3", "kept": 11, "removed": [12, 13]}],
    })
    assert g.merged[0].removed == [12, 13]
