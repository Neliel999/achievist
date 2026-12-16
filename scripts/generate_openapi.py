"""Regenerate the committed OpenAPI contract (openapi.json at the repo root).

    python scripts/generate_openapi.py

tests/test_openapi_schema.py fails the test suite when the committed file
drifts from what the app serves, so run this and commit the result in the
same PR as any intentional API-surface change (issue #96).
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import app


def main() -> None:
    schema = app.openapi()
    out = ROOT / "openapi.json"
    out.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
