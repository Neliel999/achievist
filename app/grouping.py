"""Cross-platform grouping helpers.

Pure functions over plain rows — the SQL that feeds them lives in app.main,
so the matching rules can be tested without a database.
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


# Edition suffixes and regional/platform markers that stop two listings of
# the same game from sharing a title ("Hades Deluxe Edition", "Catherine
# (Japan)"). Whole words only, so "World of Warcraft" keeps its "World".
_STRIP = re.compile(
    r"\b(?:deluxe|goty|game of the year|definitive edition|complete edition|ultimate edition|"
    r"collector'?s? edition|standard edition|gold edition|legendary edition|edition|"
    r"remastered|remaster|hd|japan|japanese|jp|europe|european|eu|usa|us|uk|asia|korea|korean|"
    r"chinese|traditional chinese|simplified chinese|english|global|international|"
    r"pc|windows|win32|xbox one|xbox series x\|s|ps3|ps4|ps5|playstation 3|playstation 4|playstation 5|"
    r"psvita|ps vita|steam|gog|switch|nintendo switch|mac|macos|linux)\b",
    re.IGNORECASE,
)


def normalize_title(name: str) -> str:
    """Folded title with edition/regional markers removed — the name-based
    grouping key. "Catherine (Japan)" -> "catherine"."""
    text = _fold(_STRIP.sub(" ", name)).replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]", " ", text).split())


def build_suggestions(rows: list[dict], dismissed: set[tuple[int, int]]) -> list[list[int]]:
    """Cluster platform entries that look like the same game.

    Two entries in different groups are candidates when any rule holds:
      A: both matched the same IGDB game AND their titles agree with each
         other, or each agrees with that game's name/aliases — a shared
         igdb_id alone is not enough, because the IGDB lookup takes the first
         covered search hit for a name, so ambiguous titles can land on the
         wrong game;
      B: their normalised titles are equal and have at least two words
         (single-word titles like "Doom" or "Prey" collide across unrelated
         games);
      C: one's normalised title is a multi-word IGDB alternative name of
         the other.
    Dismissed pairs never link. Returns clusters of >= 2 platform_game_ids,
    each sorted, ordered by first id.
    """
    parent = {r["platform_game_id"]: r["platform_game_id"] for r in rows}
    group_of = {r["platform_game_id"]: r["canonical_game_id"] or -r["platform_game_id"] for r in rows}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        if group_of[a] != group_of[b] and (min(a, b), max(a, b)) not in dismissed:
            parent[find(a)] = find(b)

    def multi_word(key: str) -> bool:
        return len(key.split()) >= 2

    by_igdb: dict[int, list[int]] = defaultdict(list)
    by_title: dict[str, list[int]] = defaultdict(list)
    by_alias: dict[str, list[int]] = defaultdict(list)
    prepared: dict[int, tuple[str, frozenset[str], frozenset[str]]] = {}
    for r in rows:
        pid = r["platform_game_id"]
        title = normalize_title(r["name"])
        alias_keys = {normalize_title(a) for a in r["aliases"]} - {""}
        # every name this entry's IGDB record answers to
        names = alias_keys | {normalize_title(r["igdb_name"] or "")} - {""}
        prepared[pid] = (title, frozenset(alias_keys), frozenset(names))
        if r["igdb_id"]:
            by_igdb[r["igdb_id"]].append(pid)
        if multi_word(title):
            by_title[title].append(pid)
        for key in alias_keys:
            if multi_word(key):
                by_alias[key].append(pid)

    def name_evidence(a: int, b: int) -> bool:
        ta, _, names_a = prepared[a]
        tb, _, names_b = prepared[b]
        return ta == tb or (ta in names_b and tb in names_a)

    for bucket in by_igdb.values():
        for i, a in enumerate(bucket):
            for b in bucket[i + 1:]:
                if name_evidence(a, b):
                    union(a, b)
    for bucket in by_title.values():
        for other in bucket[1:]:
            union(bucket[0], other)
    for pid, (title, _, _) in prepared.items():
        if multi_word(title):
            for other in by_alias.get(title, ()):
                if other != pid:
                    union(pid, other)

    clusters: dict[int, list[int]] = defaultdict(list)
    for r in rows:
        clusters[find(r["platform_game_id"])].append(r["platform_game_id"])
    return sorted(
        (sorted(ids) for ids in clusters.values() if len(ids) >= 2),
        key=lambda ids: ids[0],
    )
