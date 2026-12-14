"""
Local platform-icon overrides (PLATFORM_ICONS_DIR).

An operator can drop their own icon files into a directory mounted into the
container (read-only, e.g. ./platform-icons:/data/platform-icons:ro). Files
named <platform>.<ext> — <platform> a key of the PLATFORMS registry (steam,
xbox, psn, ...), <ext> one of svg/png/webp — become the platform "stickers"
in the UI; when several formats exist for one platform, svg > png > webp.
Console-scoped variants <platform>-<CONSOLE>.<ext> (e.g. psn-PS5.svg; the
separator is "-", not ":", so the files also work on Windows/macOS mounts)
become the icons on that console's chips. Anything else in the directory
(unknown names, other extensions, oversized files, symlinks pointing out of
the dir) is ignored — files with an allowed extension but a non-matching
name are logged at warning so they are not silently dropped. Unset/empty
PLATFORM_ICONS_DIR disables the feature entirely: the manifest is empty and
the UI keeps the stock dot + label badges.

The dir is scanned once at startup (app.main lifespan calls load_icons());
the routes read the scanned state and only scan lazily if they are hit before
that. Config lives in app/config.py and is read at scan time, so tests can
monkeypatch it. Icons are served same-origin by app/routers/platform_icons.py
with an extension allowlist, explicit Content-Type, nosniff, a per-file size
cap and a path-containment check; the frontend renders them via <img>, so SVG
scripts never execute (the sandboxed CSP additionally covers direct
navigation to the file URL).
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from pathlib import Path

from app import config
from app.platforms import PLATFORMS

log = logging.getLogger(__name__)

# Formats served as-is, with the explicit Content-Type each is sent under.
# Order is the priority when several exist for one platform.
EXTENSION_PRIORITY: tuple[tuple[str, str], ...] = (
    (".svg", "image/svg+xml"),
    (".png", "image/png"),
    (".webp", "image/webp"),
)
_CONTENT_TYPES = dict(EXTENSION_PRIORITY)
_PRIORITY = {ext: i for i, (ext, _) in enumerate(EXTENSION_PRIORITY)}

# Per-file size cap. A badge "sticker" has no business being bigger than this,
# and the cap bounds what the serving route will read into memory.
MAX_ICON_BYTES = 1024 * 1024

# Where the manifest and the icon files live.
URL_PREFIX = "/api/platform-icons"

# Scan results, replaced wholesale by load_icons(): None until the first load
# (startup, or lazily on the first request).
_state: dict | None = None


# Console tag in a console-scoped icon name: uppercase alnum, matching the tokens
# PSN reports (PS3, PS4, PS5, PSVITA, PSPC, ...). Platform keys contain no "-",
# so the first "-" separates platform from console.
_CONSOLE_TAG = re.compile(r"[A-Z0-9]{1,16}")


def parse_icon_name(filename: str) -> tuple[str, str] | None:
    """Split a dir entry into (key, ext) if it is a servable icon name, else
    None. key is <platform> or <platform>-<CONSOLE> (psn-PS5), <platform> a
    PLATFORMS key, <ext> an allowed extension."""
    if not filename or "/" in filename or "\\" in filename or filename in {".", ".."}:
        return None
    stem, dot, ext = filename.rpartition(".")
    ext = f".{ext.lower()}"
    if not dot or ext not in _PRIORITY:
        return None
    if stem in PLATFORMS:
        return stem, ext
    platform, dash, console = stem.partition("-")
    if dash and platform in PLATFORMS and _CONSOLE_TAG.fullmatch(console):
        return f"{platform}-{console}", ext
    return None


def content_type_for(filename: str) -> str:
    return _CONTENT_TYPES[f".{filename.rpartition('.')[2].lower()}"]


def scan_icons(icons_dir: str) -> tuple[dict[str, str], str, Path]:
    """Scan icons_dir once. Returns (icons, etag, base) where icons maps
    key (<platform> or <platform>-<CONSOLE>) -> filename (the winner by
    format priority) and etag hashes the mapping, so a changed set of icons
    changes the manifest's ETag."""
    base = Path(icons_dir)
    base_resolved = base.resolve()
    best: dict[str, tuple[int, str]] = {}
    try:
        entries = sorted(os.listdir(icons_dir))
    except OSError as exc:
        log.warning("platform-icons: cannot read PLATFORM_ICONS_DIR %r: %s", icons_dir, exc)
        return {}, _manifest_etag({}), base
    for entry in entries:
        parsed = parse_icon_name(entry)
        if parsed is None:
            # Loud for files with an allowed image extension that don't match
            # the naming scheme (so they are not silently dropped); quiet for
            # everything else (notes.txt, .DS_Store, ...).
            entry_ext = f".{entry.rpartition('.')[2].lower()}" if "." in entry else ""
            if entry_ext in _PRIORITY:
                log.warning(
                    "platform-icons: ignoring %s — not named "
                    "<platform>.<ext> or <platform>-<CONSOLE>.<ext>", entry,
                )
            else:
                log.debug("platform-icons: ignoring %s (extension not served)", entry)
            continue
        key, ext = parsed
        path = base / entry
        try:
            # resolve() also rejects symlinks pointing out of the icons dir.
            if path.resolve().parent != base_resolved or not path.is_file():
                continue
            if path.stat().st_size > MAX_ICON_BYTES:
                log.warning(
                    "platform-icons: ignoring %s — over the %d-byte cap",
                    entry, MAX_ICON_BYTES,
                )
                continue
        except OSError:
            continue
        priority = _PRIORITY[ext]
        if key not in best or priority < best[key][0]:
            best[key] = (priority, entry)
    icons = {key: filename for key, (_, filename) in best.items()}
    return icons, _manifest_etag(icons), base


def _manifest_etag(icons: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for platform in sorted(icons):
        digest.update(f"{platform}={icons[platform]}\n".encode())
    return f'"{digest.hexdigest()}"'


def load_icons() -> dict:
    """(Re)scan PLATFORM_ICONS_DIR and replace the module state. Called once
    at startup; config is read here so tests can monkeypatch it."""
    global _state
    icons_dir = (config.PLATFORM_ICONS_DIR or "").strip()
    if not icons_dir:
        _state = {"base_dir": None, "icons": {}, "etag": _manifest_etag({})}
    else:
        icons, etag, base = scan_icons(icons_dir)
        _state = {"base_dir": base, "icons": icons, "etag": etag}
        if icons:
            log.info(
                "platform-icons: %d custom icon(s) from %s: %s",
                len(icons), icons_dir, ", ".join(sorted(icons)),
            )
        else:
            log.info("platform-icons: PLATFORM_ICONS_DIR=%s has no usable icons", icons_dir)
    return _state


def get_state() -> dict:
    """The scanned state, scanning lazily if startup has not run yet (e.g.
    ASGI harnesses that skip the lifespan)."""
    return _state if _state is not None else load_icons()


def icon_url(filename: str) -> str:
    return f"{URL_PREFIX}/{filename}"


def resolve_icon_path(filename: str) -> Path | None:
    """Absolute path of `filename` inside the scanned icons dir, or None when
    it is not a servable icon: not a <platform>.<allowed-ext> name, or it
    escapes the dir (dot segments, absolute paths, symlinks out)."""
    state = get_state()
    if state["base_dir"] is None:
        return None
    if parse_icon_name(filename) is None:
        return None
    base = state["base_dir"].resolve()
    candidate = (base / filename).resolve()
    if candidate.parent != base:
        return None
    return candidate
