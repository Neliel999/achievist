"""
The committed openapi.json must match the live app's schema.

Issue #96: openapi.json (repo root) is the typed-contract artifact that feeds
codegen (issue #26, step 2). The backend CI job runs pytest, so this test is
the "CI fails if stale" check: any route added, removed or reshaped without
regenerating the file fails the build. Regenerate with
`python scripts/dump_openapi.py` and commit the result in the same PR.
"""

import json
from pathlib import Path

from app.main import app

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_committed_openapi_json_matches_the_live_app():
    committed = (REPO_ROOT / "openapi.json").read_text(encoding="utf-8")
    live = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    assert committed == live, (
        "openapi.json is stale — regenerate it with `python scripts/dump_openapi.py` "
        "and commit the result in the same PR that changed the routes"
    )
