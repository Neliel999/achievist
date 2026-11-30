"""Cross-platform grouping helpers.

Pure functions over plain rows — the SQL that feeds them lives in app.main,
so the rules can be tested without a database.
"""

import re
import unicodedata
from collections import defaultdict


def _fold(name: str) -> str:
    """Lowercase with accents folded away."""
    text = unicodedata.normalize("NFKD", name)
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


def normalize_achievement(name: str | None) -> str:
    """Case-, accent- and punctuation-insensitive achievement name:
    "Déjà Vu: 100%!" and "deja vu 100" both become "dejavu100"."""
    return re.sub(r"[^a-z0-9]", "", _fold(name or ""))


def merge_progress(rows: list[dict]) -> dict[int, dict]:
    """Merged achievement progress per canonical game.

    Achievements with the same normalised name on several entries of the
    group count once and are earned when unlocked on any of them; everything
    else counts on its own. `rows` are {gkey, platform_game_id,
    achievement_id, name, unlocked}; the result maps gkey to
    {"earned", "total", "pct"} and has no entry for a group without rows.
    """
    keys: dict[int, set[str]] = defaultdict(set)
    earned: dict[int, set[str]] = defaultdict(set)
    for r in rows:
        gkey = r["gkey"]
        key = normalize_achievement(r["name"]) or f"u:{r['achievement_id']}"
        keys[gkey].add(key)
        if r["unlocked"]:
            earned[gkey].add(key)
    return {
        gkey: {
            "earned": len(earned[gkey]),
            "total": len(total_keys),
            "pct": round(len(earned[gkey]) / len(total_keys) * 100, 1),
        }
        for gkey, total_keys in keys.items()
    }
