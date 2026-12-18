"""
The platform token files are long-lived credentials persisted under
config.DATA_DIR (the ``/data`` volume). Written under the default umask they
come out 0644 — world readable — so the single shared read/write path in
app/auth.py (used by app/platforms/xbox_auth.py and app/platforms/psn_auth.py)
must land them at 0600 and tighten a file left behind by an older build.
These tests run without a database or network: the secret path is a tmp_path
file and the secret is a stub.
"""

import os
import stat
from pathlib import Path

import pytest

from app import auth
from app.platforms import psn_auth, xbox_auth

# Stub only — never a real platform credential.
STUB_TOKEN = "stub-refresh-token-not-a-real-credential"

# The per-platform modules delegate to the shared helpers above; these wiring
# tests pin that delegation at their _TOKEN_FILE.
AUTH_MODULES = [
    pytest.param(xbox_auth, xbox_auth.load_refresh_token, xbox_auth._save_refresh_token, id="xbox"),
    pytest.param(psn_auth, psn_auth.load_refresh_token, psn_auth._save_refresh_token, id="psn"),
]


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


@pytest.mark.parametrize("pre_existing_mode", [None, 0o644])
def test_save_writes_0600(pre_existing_mode, tmp_path):
    """A freshly created secret file is 0600, and so is one left at 0644:
    the atomic write (mkstemp + os.replace) installs the temp file's 0600
    inode, so the stale wider mode never survives the rewrite."""
    secret_file = tmp_path / "refresh_token.txt"
    if pre_existing_mode is not None:
        secret_file.write_text("old")
        secret_file.chmod(pre_existing_mode)

    auth.save_secret_file(secret_file, STUB_TOKEN)

    assert secret_file.read_text() == STUB_TOKEN
    assert _mode(secret_file) == 0o600
    # The atomic write must not leave temp files behind.
    assert [p for p in tmp_path.iterdir() if p.name.startswith(".secret-")] == []


def test_save_creates_missing_parent_dirs(tmp_path):
    secret_file = tmp_path / "nested" / "state" / "refresh_token.txt"

    auth.save_secret_file(secret_file, STUB_TOKEN)

    assert secret_file.read_text() == STUB_TOKEN
    assert _mode(secret_file) == 0o600


def test_load_tightens_existing_loose_file(tmp_path):
    """Loading a secret left at 0644 by an older build tightens it to 0600."""
    secret_file = tmp_path / "refresh_token.txt"
    secret_file.write_text(STUB_TOKEN)
    secret_file.chmod(0o644)

    assert auth.read_secret_file(secret_file) == STUB_TOKEN

    assert _mode(secret_file) == 0o600


def test_load_missing_file_still_returns_none(tmp_path):
    """The permission tightening must not turn "not signed in" into an error."""
    assert auth.read_secret_file(tmp_path / "absent.txt") is None


def test_load_strips_surrounding_whitespace(tmp_path):
    secret_file = tmp_path / "refresh_token.txt"
    secret_file.write_text(f"  {STUB_TOKEN}\n")

    assert auth.read_secret_file(secret_file) == STUB_TOKEN


def test_load_blank_file_returns_none(tmp_path):
    secret_file = tmp_path / "refresh_token.txt"
    secret_file.write_text("  \n")

    assert auth.read_secret_file(secret_file) is None


def test_chmod_failure_is_non_fatal(tmp_path, monkeypatch):
    """A read-only-ish data-dir mount must not break sign-in: saving uses the
    atomic 0600 write (no chmod involved) and the load-side tighten only logs."""
    secret_file = tmp_path / "refresh_token.txt"

    def boom(path, mode):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(os, "chmod", boom)

    auth.save_secret_file(secret_file, STUB_TOKEN)  # must not raise
    assert secret_file.read_text() == STUB_TOKEN
    assert _mode(secret_file) == 0o600  # mkstemp created it 0600 despite the chmod failure
    assert auth.read_secret_file(secret_file) == STUB_TOKEN  # load-side tighten failure is swallowed


def test_save_failure_warns_but_never_raises(tmp_path, monkeypatch, caplog):
    """A read-only data dir must not break the sign-in that called save:
    the failure is logged (path + error, never the secret) and swallowed."""
    secret_file = tmp_path / "refresh_token.txt"

    def boom(path, value):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(auth, "write_secret_file", boom)

    auth.save_secret_file(secret_file, STUB_TOKEN)  # must not raise

    assert not secret_file.exists()
    assert STUB_TOKEN not in caplog.text
    assert "read-only filesystem" in caplog.text


@pytest.mark.parametrize(("module", "load", "save"), AUTH_MODULES)
def test_platform_modules_delegate_to_the_shared_helpers(module, load, save, tmp_path, monkeypatch):
    """xbox_auth/psn_auth load/save through auth.read/save_secret_file (spied),
    at their _TOKEN_FILE."""
    token_file = tmp_path / "refresh_token.txt"
    monkeypatch.setattr(module, "_TOKEN_FILE", token_file)
    calls = []
    monkeypatch.setattr(
        module, "read_secret_file",
        lambda p: calls.append(("read", p)) or auth.read_secret_file(p),
    )
    monkeypatch.setattr(
        module, "save_secret_file",
        lambda p, v: calls.append(("save", p)) or auth.save_secret_file(p, v),
    )

    assert load() is None  # not signed in yet
    save(STUB_TOKEN)

    assert token_file.read_text() == STUB_TOKEN
    assert _mode(token_file) == 0o600
    assert load() == STUB_TOKEN
    assert ("save", token_file) in calls
    assert ("read", token_file) in calls


def test_secret_file_paths_derive_from_config_data_dir():
    """Every credential-file location derives from config.DATA_DIR — the only
    hard-coded default data path lives in app/config.py."""
    from app import config

    assert xbox_auth._TOKEN_FILE == Path(config.DATA_DIR) / "xbox_refresh_token.txt"
    assert psn_auth._TOKEN_FILE == Path(config.DATA_DIR) / "psn_refresh_token.txt"
    assert auth.ADMIN_PASSWORD_FILE == Path(config.DATA_DIR) / "admin_initial_password.txt"
    if not os.getenv("IMG_PROXY_CACHE_DIR"):
        assert config.IMG_PROXY_CACHE_DIR == os.path.join(config.DATA_DIR, "img_cache")
