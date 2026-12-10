"""
The Xbox, PSN and Ubisoft tokens are long-lived credentials persisted to the
``/data`` volume. Written under the default umask they come out 0644 — world
readable — so all three modules must land them at 0600 and tighten a file left
behind by an older build. These tests run without a database or network: the
token path is monkeypatched to a tmp_path file and the token is a stub.
"""

import os
import stat
from pathlib import Path

import pytest

from app import psn_auth, ubisoft_auth, xbox_auth

# Stub only — never a real platform credential.
STUB_TOKEN = "stub-refresh-token-not-a-real-credential"

# (module, its private load function) — xbox's loader is public, psn's is not.
LOADERS = [
    pytest.param(xbox_auth, xbox_auth.load_refresh_token, id="xbox"),
    pytest.param(psn_auth, psn_auth._load_refresh_token, id="psn"),
]
MODULES = [
    pytest.param(xbox_auth, id="xbox"),
    pytest.param(psn_auth, id="psn"),
]


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


@pytest.mark.parametrize("pre_existing_mode", [None, 0o644])
@pytest.mark.parametrize("module", MODULES)
def test_save_writes_0600(module, pre_existing_mode, tmp_path, monkeypatch):
    """A freshly created token file is 0600, and so is one left at 0644.

    Rewriting an existing file keeps its mode, so the stale-permissions case
    needs the explicit chmod after the write just as much as a first write.
    """
    token_file = tmp_path / "refresh_token.txt"
    if pre_existing_mode is not None:
        token_file.write_text("old")
        token_file.chmod(pre_existing_mode)
    monkeypatch.setattr(module, "_TOKEN_FILE", token_file)

    module._save_refresh_token(STUB_TOKEN)

    assert token_file.read_text() == STUB_TOKEN
    assert _mode(token_file) == 0o600
    # The atomic write (mkstemp + os.replace) must not leave temp files behind.
    assert [p for p in tmp_path.iterdir() if p.name.startswith(".secret-")] == []


@pytest.mark.parametrize(("module", "load"), LOADERS)
def test_load_tightens_existing_loose_file(module, load, tmp_path, monkeypatch):
    """Loading a token left at 0644 by an older build tightens it to 0600."""
    token_file = tmp_path / "refresh_token.txt"
    token_file.write_text(STUB_TOKEN)
    token_file.chmod(0o644)
    monkeypatch.setattr(module, "_TOKEN_FILE", token_file)

    assert load() == STUB_TOKEN

    assert _mode(token_file) == 0o600


@pytest.mark.parametrize(("module", "load"), LOADERS)
def test_load_missing_file_still_returns_none(module, load, tmp_path, monkeypatch):
    """The permission tightening must not turn "not signed in" into an error."""
    monkeypatch.setattr(module, "_TOKEN_FILE", tmp_path / "absent.txt")

    assert load() is None


def test_ubisoft_save_writes_both_token_files_0600(tmp_path, monkeypatch):
    """The Ubisoft rememberMe ticket AND the session ticket are credentials."""
    token_file = tmp_path / "ubisoft_remember_me.txt"
    session_file = tmp_path / "ubisoft_session.txt"
    monkeypatch.setattr(ubisoft_auth, "_TOKEN_FILE", token_file)
    monkeypatch.setattr(ubisoft_auth, "_SESSION_FILE", session_file)

    ubisoft_auth._save_session("stub-session-ticket", STUB_TOKEN)

    assert token_file.read_text() == STUB_TOKEN
    assert session_file.read_text() == "stub-session-ticket"
    assert _mode(token_file) == 0o600
    assert _mode(session_file) == 0o600


def test_ubisoft_load_tightens_existing_loose_file(tmp_path, monkeypatch):
    token_file = tmp_path / "ubisoft_remember_me.txt"
    token_file.write_text(STUB_TOKEN)
    token_file.chmod(0o644)
    monkeypatch.setattr(ubisoft_auth, "_TOKEN_FILE", token_file)
    monkeypatch.setattr(ubisoft_auth, "_SESSION_FILE", tmp_path / "absent_session.txt")

    assert ubisoft_auth._load_remember_me() == STUB_TOKEN

    assert _mode(token_file) == 0o600


@pytest.mark.parametrize(("module", "load"), LOADERS)
def test_chmod_failure_is_non_fatal(module, load, tmp_path, monkeypatch):
    """A read-only-ish /data mount must not break sign-in: saving uses the
    atomic 0600 write (no chmod involved) and the load-side tighten only logs."""
    token_file = tmp_path / "refresh_token.txt"
    monkeypatch.setattr(module, "_TOKEN_FILE", token_file)

    def boom(path, mode):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(os, "chmod", boom)

    module._save_refresh_token(STUB_TOKEN)  # must not raise
    assert token_file.read_text() == STUB_TOKEN
    assert _mode(token_file) == 0o600  # mkstemp created it 0600 despite the chmod failure
    assert load() == STUB_TOKEN  # load-side tighten failure is swallowed
