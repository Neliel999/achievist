"""The committed openapi.json must match what the app serves.

Issue #96 adds typed response models router by router; each of those PRs
regenerates openapi.json. This test is the CI staleness check: it runs with
the backend suite, so a PR that changes the API surface without regenerating
the committed schema fails the build. Regenerate with:

    python scripts/generate_openapi.py
"""

import json
from pathlib import Path

from app.main import app

OPENAPI_PATH = Path(__file__).resolve().parent.parent / "openapi.json"


def test_committed_openapi_json_is_up_to_date():
    served = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    assert OPENAPI_PATH.exists(), (
        "openapi.json is missing at the repo root — generate it with "
        "`python scripts/generate_openapi.py` and commit it"
    )
    committed = OPENAPI_PATH.read_text()
    assert committed == served, (
        "openapi.json is stale — regenerate it with "
        "`python scripts/generate_openapi.py` and commit the result"
    )
