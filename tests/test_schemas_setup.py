"""
Contract tests for the sign-in flow response models (app/schemas/setup.py).
DB-free, like the other model tests (#96). The load-bearing detail is the
poll response: one model for the {"status": "pending"} and "done" shapes,
serialized with exclude_unset so the pending body keeps exactly one key.
"""

import pytest
from pydantic import ValidationError

from app.schemas.setup import (
    GogSetupResponse,
    GogSetupSubmitResponse,
    XboxSetupPollResponse,
    XboxSetupResponse,
)


def test_xbox_setup_response_shape():
    r = XboxSetupResponse.model_validate({
        "user_code": "ABCD-1234",
        "verification_uri": "https://microsoft.com/devicelogin",
        "device_code": "stub+device/code=",
        "expires_in_seconds": 900,
        "interval": 5,
        "instructions": "Go to ... and enter code ...",
    })
    assert set(r.model_dump()) == set(XboxSetupResponse.model_fields)
    # expires_in_seconds is advisory — absence is tolerated as null
    r2 = XboxSetupResponse.model_validate({
        "user_code": "ABCD-1234", "verification_uri": "https://microsoft.com/devicelogin",
        "device_code": "stub+device/code=", "expires_in_seconds": None,
        "interval": 5, "instructions": "x",
    })
    assert r2.expires_in_seconds is None
    # the flow cannot run without a user code, verification URI or device code
    with pytest.raises(ValidationError):
        XboxSetupResponse.model_validate({
            "user_code": None, "verification_uri": None, "device_code": None,
            "expires_in_seconds": None, "interval": 5, "instructions": "x",
        })


def test_xbox_poll_pending_body_keeps_exactly_one_key():
    pending = XboxSetupPollResponse.model_validate({"status": "pending"})
    # the route declares response_model_exclude_unset=True
    assert pending.model_dump(exclude_unset=True) == {"status": "pending"}


def test_xbox_poll_done_body_carries_all_fields():
    done = XboxSetupPollResponse.model_validate({
        "status": "done",
        "xuid": "2533274790396104",
        "message": "Xbox authenticated successfully. ...",
        "env_hint": "You can also set XBOX_REFRESH_TOKEN=... in your .env ...",
    })
    dumped = done.model_dump(exclude_unset=True)
    assert set(dumped) == {"status", "xuid", "message", "env_hint"}
    # without exclude_unset all four keys serialize (defaults included)
    assert set(done.model_dump()) == set(XboxSetupPollResponse.model_fields)


def test_gog_shapes():
    g = GogSetupResponse(authorize_url="https://embed.gog.com/auth?client_id=stub")
    assert g.model_dump() == {"authorize_url": g.authorize_url}
    s = GogSetupSubmitResponse.model_validate({
        "status": "connected", "id": 7, "external_id": "123456789", "username": None,
    })
    assert s.username is None  # nullable stays null
    assert set(s.model_dump()) == set(GogSetupSubmitResponse.model_fields)
