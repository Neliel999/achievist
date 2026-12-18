"""Module-boundary rules for app/ (issue #97).

* No module imports another app module's private names
  (``from app.x import _y`` / ``import app.x._y``), at any nesting level —
  a private name belongs to its own module; cross-module consumers use the
  public API (SyncService, jobs.enrich_*, exophase.match_title(), ...).
* app/sync.py and app/jobs.py never import each other, not even deferred
  inside a function body — that deferred import was the cycle the
  SyncService refactor removed; the wiring is now jobs.register(service)
  subscribing kick_enrichment to the service's on_finished list.
"""

import ast

from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent / "app"


def _iter_app_files():
    for path in sorted(APP_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        yield path


def _private_app_imports(path: Path) -> list[tuple[int, str]]:
    """Every import of an underscore-prefixed name from an app module,
    including function-level (deferred) imports — ast.walk sees them all."""
    tree = ast.parse(path.read_text())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app"):
            for alias in node.names:
                if alias.name.startswith("_"):
                    found.append((node.lineno, f"from {node.module} import {alias.name}"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("app.") and alias.name.rsplit(".", 1)[-1].startswith("_"):
                    found.append((node.lineno, f"import {alias.name}"))
    return found


def test_no_cross_module_private_imports_in_app():
    violations = [
        f"{path.relative_to(APP_DIR)}:{lineno}: {stmt}"
        for path in _iter_app_files()
        for lineno, stmt in _private_app_imports(path)
    ]
    assert violations == [], (
        "private names must not be imported across app modules:\n  " + "\n  ".join(violations)
    )


def _imports_of(path: Path, target_module: str) -> list[int]:
    """Line numbers of every import that binds `target_module` (e.g. app.jobs)
    in `path` — including the indirect forms `from app import jobs`,
    `from app import jobs as j` and `from . import jobs`, which bind the same
    module and would reintroduce the same cycle."""
    leaf = target_module.rsplit(".", 1)[-1]
    tree = ast.parse(path.read_text())
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module == target_module:
                hits.append(node.lineno)
            elif (node.module == "app" or node.module is None) and any(
                a.name == leaf for a in node.names
            ):
                # from app import jobs / from . import jobs
                hits.append(node.lineno)
        elif isinstance(node, ast.Import) and any(a.name == target_module for a in node.names):
            hits.append(node.lineno)
    return hits


def test_sync_and_jobs_never_import_each_other():
    sync_py = APP_DIR / "sync.py"
    jobs_py = APP_DIR / "jobs.py"
    assert _imports_of(sync_py, "app.jobs") == [], "app/sync.py must not import app.jobs (cycle)"
    assert _imports_of(jobs_py, "app.sync") == [], "app/jobs.py must not import app.sync (cycle)"
