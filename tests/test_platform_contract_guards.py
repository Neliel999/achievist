"""Structural guards for the #102 platform/sync cutover.

Platform modules are DB-free and method-minimal by contract: they implement
``external_id_for()`` + ``fetch() -> SyncResult`` and delegate every write to
``app/sync.py::run_platform_sync``. The registry test
(``test_platforms_registry.py``) only checks that ``fetch`` was overridden, so
these guards pin the rest of the acceptance criteria structurally:

* no module under ``app/platforms/`` imports ``app.db`` — absolute, aliased,
  relative or deferred inside a function (any AST depth);
* ``Platform`` has no ``sync()`` method (the transitional adapter was removed;
  ``run_platform_sync()`` is the single orchestrator);
* ``run_platform_sync()``'s ordering and wiring hold without a database:
  maintenance runs after the linked-account upsert and before the known-state
  snapshot, rotated credentials are persisted only when ``fetch()`` returned
  them, ``dedupe`` is passed to ``persist_sync_result`` iff declared, and an
  unknown ``SYNC_MAINTENANCE`` action raises before any repository call.

The last group stubs the repository names at the module boundary
(``app.sync`` imports them at module level), the same DB-free pattern as
``test_sync_progress_accounts.py``; ``test_sync_contract.py`` covers the same
wiring against Postgres.
"""

import ast

from pathlib import Path

import pytest

from app import sync
from app.platforms import PLATFORMS
from app.platforms.base import KnownSyncState, Platform, SyncResult

APP_DIR = Path(__file__).resolve().parent.parent / "app"
PLATFORMS_DIR = APP_DIR / "platforms"


def _is_db_module(module: str) -> bool:
    return module == "app.db" or module.startswith("app.db.")


def _relative_module(node: ast.ImportFrom, parts: list[str], is_package: bool) -> str | None:
    package = parts if is_package else parts[:-1]
    if node.level - 1 > len(package):
        return None
    base = package[: len(package) - (node.level - 1)]
    if node.module:
        base = base + node.module.split(".")
    return ".".join(base)


def _db_imports_in_source(source: str, path: str) -> list[tuple[int, str]]:
    """Every ``app.db`` import in `source`, at any depth, alias or relative form."""
    rel = Path(path).with_suffix("")
    parts = list(rel.parts)
    is_package = bool(parts) and parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]

    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_db_module(alias.name):
                    found.append((node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                module = _relative_module(node, parts, is_package)
            else:
                module = node.module
            if module is None:
                continue
            if _is_db_module(module):
                names = ", ".join(alias.name for alias in node.names)
                found.append((node.lineno, f"from {module} import {names}"))
            elif module == "app" and any(alias.name == "db" for alias in node.names):
                names = ", ".join(
                    alias.name if alias.asname is None else f"{alias.name} as {alias.asname}"
                    for alias in node.names
                )
                found.append((node.lineno, f"from app import {names}"))
    return found


def _platform_db_imports(path: Path) -> list[tuple[int, str]]:
    return _db_imports_in_source(path.read_text(), str(path.relative_to(APP_DIR.parent)))


def test_platform_modules_never_import_app_db():
    files = sorted(PLATFORMS_DIR.glob("*.py"))
    assert files, "no platform modules found to scan"
    violations = [
        f"app/platforms/{path.name}:{lineno}: {stmt}"
        for path in files
        for lineno, stmt in _platform_db_imports(path)
    ]
    assert violations == [], (
        "platform modules must stay DB-free (issue #102) — app.db imported in:\n  "
        + "\n  ".join(violations)
    )


@pytest.mark.parametrize(
    ("source", "expected_lines"),
    [
        ("import app.db\n", [1]),
        ("import app.db.repositories.sync as repo\n", [1]),
        ("from app.db import get_pool\n", [1]),
        ("from app.db.repositories.accounts import upsert_account\n", [1]),
        ("from app import db\n", [1]),
        ("from app import db as database\n", [1]),
        ("from ..db import get_pool\n", [1]),
        ("from .. import db\n", [1]),
        ("def fetch():\n    import app.db\n", [2]),
        ("def load():\n    from app.db import get_pool\n", [2]),
        # not app.db: sibling module with a shared prefix, normal imports
        ("import app.db_helpers\n", []),
        ("from app import sync\n", []),
    ],
)
def test_db_import_detector_catches_every_form(source, expected_lines):
    """The AST guard must not let an alias, nesting or relative form slip by."""
    found = _db_imports_in_source(source, "app/platforms/stub.py")
    assert [lineno for lineno, _ in found] == expected_lines


def test_platform_base_has_no_sync_method():
    assert not hasattr(Platform, "sync"), (
        "Platform.sync() was removed in #102; run_platform_sync() in app/sync.py "
        "is the only sync orchestrator"
    )


@pytest.mark.parametrize("key,cls", list(PLATFORMS.items()))
def test_platform_implementations_do_not_reintroduce_sync(key, cls):
    assert not hasattr(cls, "sync"), (
        f"{cls.__name__} must not define sync() (issue #102); implement fetch() instead"
    )


_ACCOUNT = {
    "id": 7,
    "user_id": 1,
    "platform": "stub",
    "external_id": "sid",
    "credentials": {"refresh_token": "old-stub-token"},
}


class _StubPlatform(Platform):
    KEY = "stub"
    LABEL = "Stub"

    def __init__(self, events: list[tuple], *, result: SyncResult | None = None,
                 maintenance: tuple[str, ...] = ()) -> None:
        self._events = events
        self._result = result if result is not None else SyncResult()
        self.SYNC_MAINTENANCE = maintenance
        self.fetch_calls: list[tuple] = []

    async def external_id_for(self, account):
        return account["external_id"]

    async def fetch(self, account, known, progress):
        self.fetch_calls.append((account, known, progress))
        self._events.append(("fetch", account, known, progress))
        return self._result


def _patch_repositories(monkeypatch, events: list[tuple], known: KnownSyncState | None = None) -> KnownSyncState:
    """Stub every repository run_platform_sync calls, recording each call in order."""
    known = known if known is not None else KnownSyncState()

    async def upsert_linked_account(conn, user_id, platform, external_id):
        events.append(("upsert_linked_account", conn, user_id, platform, external_id))
        return 42

    async def delete_other_accounts_for_platform(conn, user_id, platform, keep_external_id):
        events.append(("delete_other_accounts_for_platform", conn, user_id, platform, keep_external_id))

    async def repair_legacy_gog_exophase_rows(conn, linked_account_id):
        events.append(("repair_legacy_gog_exophase_rows", conn, linked_account_id))

    async def build_fetch_known(conn, platform, linked_account_id):
        events.append(("build_fetch_known", conn, platform, linked_account_id))
        return known

    async def set_account_credentials(conn, account_id, credentials):
        events.append(("set_account_credentials", conn, account_id, credentials))

    async def persist_sync_result(conn, platform, linked_account_id, result, *, dedupe=False):
        events.append(("persist_sync_result", conn, platform, linked_account_id, result, dedupe))

    monkeypatch.setattr(sync, "upsert_linked_account", upsert_linked_account)
    monkeypatch.setattr(sync, "delete_other_accounts_for_platform", delete_other_accounts_for_platform)
    monkeypatch.setattr(sync, "repair_legacy_gog_exophase_rows", repair_legacy_gog_exophase_rows)
    monkeypatch.setattr(sync, "build_fetch_known", build_fetch_known)
    monkeypatch.setattr(sync, "set_account_credentials", set_account_credentials)
    monkeypatch.setattr(sync, "persist_sync_result", persist_sync_result)
    return known


async def test_maintenance_runs_after_upsert_before_known_and_fetch(monkeypatch):
    events: list[tuple] = []
    known = _patch_repositories(monkeypatch, events, KnownSyncState())
    platform = _StubPlatform(
        events,
        maintenance=("replace_other_accounts", "repair_legacy_gog_rows"),
    )
    conn = object()

    await sync.run_platform_sync(platform, _ACCOUNT, conn)

    assert [e[0] for e in events] == [
        "upsert_linked_account",
        "delete_other_accounts_for_platform",
        "repair_legacy_gog_exophase_rows",
        "build_fetch_known",
        "fetch",
        "persist_sync_result",
    ]
    calls = {e[0]: e for e in events}
    assert calls["upsert_linked_account"] == (
        "upsert_linked_account", conn, 1, "stub", "sid",
    )
    assert calls["delete_other_accounts_for_platform"] == (
        "delete_other_accounts_for_platform", conn, 1, "stub", "sid",
    )
    # maintenance receives the freshly upserted linked id, and the fetch sees
    # the exact KnownSyncState build_fetch_known returned for that account.
    assert calls["repair_legacy_gog_exophase_rows"] == (
        "repair_legacy_gog_exophase_rows", conn, 42,
    )
    assert calls["build_fetch_known"] == ("build_fetch_known", conn, "stub", 42)
    assert platform.fetch_calls[0][1] is known
    assert calls["persist_sync_result"][1:4] == (conn, "stub", 42)


@pytest.mark.parametrize(
    ("maintenance", "expect_replace", "expect_repair"),
    [
        ((), False, False),
        (("replace_other_accounts",), True, False),
        (("repair_legacy_gog_rows",), False, True),
    ],
)
async def test_maintenance_repositories_run_only_when_declared(
    monkeypatch, maintenance, expect_replace, expect_repair,
):
    events: list[tuple] = []
    _patch_repositories(monkeypatch, events)
    platform = _StubPlatform(events, maintenance=maintenance)

    await sync.run_platform_sync(platform, _ACCOUNT, object())

    names = [e[0] for e in events]
    assert ("delete_other_accounts_for_platform" in names) is expect_replace
    assert ("repair_legacy_gog_exophase_rows" in names) is expect_repair


@pytest.mark.parametrize(
    ("result", "expect_write"),
    [
        (SyncResult(credentials={"refresh_token": "rotated-stub-token"}), True),
        (SyncResult(credentials=None), False),
        (SyncResult(credentials={}), False),
    ],
)
async def test_rotated_credentials_written_only_when_returned(monkeypatch, result, expect_write):
    events: list[tuple] = []
    _patch_repositories(monkeypatch, events)
    platform = _StubPlatform(events, result=result)
    conn = object()

    await sync.run_platform_sync(platform, _ACCOUNT, conn)

    credential_calls = [e for e in events if e[0] == "set_account_credentials"]
    if expect_write:
        assert credential_calls == [
            ("set_account_credentials", conn, 7, result.credentials),
        ]
    else:
        assert credential_calls == []


@pytest.mark.parametrize(
    ("maintenance", "expected_dedupe"),
    [
        ((), False),
        (("replace_other_accounts", "repair_legacy_gog_rows"), False),
        (("dedupe_achievements",), True),
        (("replace_other_accounts", "dedupe_achievements"), True),
    ],
)
async def test_persist_receives_dedupe_iff_declared(monkeypatch, maintenance, expected_dedupe):
    events: list[tuple] = []
    _patch_repositories(monkeypatch, events)
    platform = _StubPlatform(events, maintenance=maintenance)

    await sync.run_platform_sync(platform, _ACCOUNT, object())

    persist_calls = [e for e in events if e[0] == "persist_sync_result"]
    assert len(persist_calls) == 1
    assert persist_calls[0][-1] is expected_dedupe


@pytest.mark.parametrize("bogus_action", ["not_a_real_action", "delete_everything"])
def test_unknown_maintenance_action_fails_at_import_time(bogus_action):
    """Since the declaration-hygiene level, unknown SYNC_MAINTENANCE names are
    rejected when PLATFORMS is built (app/platforms/__init__.py::
    validate_platform_maintenance) — a typo is a boot failure, not a recurring
    per-account outage inside the sync transaction. run_platform_sync itself
    no longer re-validates per account."""
    from app.platforms import validate_platform_maintenance

    class _BadPlatform(_StubPlatform):
        SYNC_MAINTENANCE = ("replace_other_accounts", bogus_action)

    with pytest.raises(RuntimeError, match=bogus_action):
        validate_platform_maintenance({"bad": _BadPlatform})
