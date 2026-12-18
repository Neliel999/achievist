"""
Contract tests for the auth response models (app/schemas/auth.py). DB-free,
like the other model tests (#96): they pin the wire contract — AuthStatus
carries the session user (or null when logged out), and the session-user key
set is exactly the get_session_user SELECT list, which response_model would
otherwise silently trim.
"""

from app.schemas.auth import AuthLoginResponse, AuthSetupResponse, AuthStatus, SessionUser


def test_auth_status_logged_out():
    s = AuthStatus.model_validate({"logged_in": False, "user": None, "needs_setup": True})
    assert s.user is None
    assert s.model_dump() == {"logged_in": False, "user": None, "needs_setup": True}


def test_auth_status_logged_in_session_user_keys():
    s = AuthStatus.model_validate({
        "logged_in": True,
        "user": {
            "id": 1, "username": "parent", "display_name": None, "avatar_url": None,
            "background_url": None, "is_admin": True, "share_stats": False,
        },
        "needs_setup": False,
    })
    assert isinstance(s.user, SessionUser)
    assert set(s.user.model_dump()) == set(SessionUser.model_fields)
    assert s.user.background_url is None  # nullable stays None


def test_setup_and_login_responses():
    setup = AuthSetupResponse.model_validate({"id": 1, "username": "parent", "is_admin": True})
    assert setup.model_dump() == {"id": 1, "username": "parent", "is_admin": True}
    login = AuthLoginResponse.model_validate({
        "id": 1, "username": "parent", "display_name": "Mom", "avatar_url": None, "is_admin": True,
    })
    assert set(login.model_dump()) == set(AuthLoginResponse.model_fields)
    assert login.avatar_url is None
