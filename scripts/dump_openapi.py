#!/usr/bin/env python3
"""Regenerate the committed openapi.json from the live FastAPI app.

Run from the repo root with the backend deps installed:

    python scripts/dump_openapi.py

tests/test_openapi_schema.py fails CI when the committed file drifts from
the app, so regenerate and commit in the same PR that changes a route.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# allow `python scripts/dump_openapi.py` from anywhere, not just as a module
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

OUT = ROOT / "openapi.json"


def main() -> None:
    # sort_keys + fixed indent keep the file byte-stable across regenerations.
    schema = app.openapi()
    OUT.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
