"""Contract tests for .vibe/bin/toolbox-dev, the allowlisted wrapper around
`toolbox run -c achievist-dev` (see [tools.bash] allowlist_extra in
.vibe/config.toml).

The wrapper is security-relevant: raw `toolbox run` is not allowlisted
because Vibe matches allow/deny on the outer shell command only, so the
wrapper's inner-command whitelist is what keeps the test loop prompt-free
without auto-approving arbitrary commands inside the container. These tests
run the wrapper with a stubbed `toolbox` first in PATH, so nothing real
executes: allowed cases must exec the stub (rc 0, stub invoked), everything
else must exit 2 without invoking the stub.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WRAPPER = REPO_ROOT / ".vibe" / "bin" / "toolbox-dev"

ALLOWED = [
    ["python3.12", "-m", "venv", "/tmp/x", "--copies"],
    ["/tmp/achievist-venv-test/bin/pytest", "-q"],
    ["/tmp/achievist-venv-test/bin/python", "-c", "print(1)"],
    ["env", "TEST_DATABASE_URL=x", "REQUIRE_DB_TESTS=1", "/tmp/achievist-venv-test/bin/pytest", "-q"],
    ["npm", "test"],
    ["npx", "vitest", "run", "src/x.test.tsx"],
    ["--", "python3.12", "--version"],
]

DENIED = [
    [],                                   # no args
    ["git", "push", "origin", "main"],    # denylist commands wrapped
    ["gh", "pr", "merge", "1"],
    ["podman", "ps"],
    ["bash", "-c", "gh pr merge 1"],
    ["rm", "-rf", "/tmp/x"],
    ["sudo", "dnf", "install", "x"],
    ["python"],                           # bare interpreter: REPL hang
    ["env", "X=1", "python"],             # env-unwrapped bare interpreter
    ["env", "X=1", "git", "push"],        # env-unwrapped denied command
    ["env"],                              # env with no command
    ["--", "git", "push"],                # after consumed '--'
    ["python3.12evil", "-c", "x"],        # no prefix bleed on whitelist tokens
    ["/tmp/evil/bin/git", "push"],        # /tmp bin dir, denied basename
    ["/tmp/evil/bin/python3.12x", "-c", "x"],
]


@pytest.fixture()
def stub_toolbox(tmp_path: Path) -> Path:
    stub = tmp_path / "toolbox"
    marker = tmp_path / "invoked"
    stub.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 0\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return stub.parent


def run_wrapper(stub_dir: Path, args: list[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PATH"] = f"{stub_dir}{os.pathsep}{env.get('PATH', '')}"
    return subprocess.run(
        [str(WRAPPER), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO_ROOT,
        timeout=30,
    )


@pytest.mark.parametrize("args", ALLOWED)
def test_wrapper_allows_test_loop_commands(stub_toolbox: Path, args: list[str]) -> None:
    result = run_wrapper(stub_toolbox, args)
    assert result.returncode == 0, result.stderr
    assert (stub_toolbox / "invoked").exists(), "stub toolbox was not exec'd"


@pytest.mark.parametrize("args", DENIED)
def test_wrapper_denies_everything_else(stub_toolbox: Path, args: list[str]) -> None:
    result = run_wrapper(stub_toolbox, args)
    assert result.returncode == 2, (args, result.returncode, result.stdout)
    assert not (stub_toolbox / "invoked").exists(), f"stub toolbox ran for denied args {args}"
