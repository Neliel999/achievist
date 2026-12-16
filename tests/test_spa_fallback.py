"""
Confinement tests for the SPA fallback handler (app.main.spa_fallback).

The handler serves real build assets (JS/CSS/images) out of the web directory
and hands index.html to everything else. The confinement check therefore has to
compare against the directory *plus* a separator: a bare prefix match also
accepts a sibling directory whose name merely starts with the same characters
(e.g. `webdist-evil` sitting next to `webdist`), so a crafted path like
`../webdist-evil/secret` would be served from outside the web root.

DB-free: the handler only touches the filesystem, and the module-level
`_WEB_DIR`/`_INDEX` globals are monkeypatched onto a tmp dir so the test never
depends on a built frontend.
"""

import json
import os

import pytest

from app import main as main_module

pytestmark = pytest.mark.asyncio


@pytest.fixture
def web_root(tmp_path, monkeypatch):
    """A fake web dir plus a poisoned sibling, wired into app.main globals."""
    web_dir = tmp_path / "webdist"
    web_dir.mkdir()
    index = web_dir / "index.html"
    index.write_text("<!doctype html><title>spa shell</title>", encoding="utf-8")
    asset = web_dir / "assets" / "app.js"
    asset.parent.mkdir()
    asset.write_text("console.log('built asset');", encoding="utf-8")

    # Sibling directory sharing the `webdist` prefix: the exact shape the
    # prefix check used to wave through.
    evil_dir = tmp_path / "webdist-evil"
    evil_dir.mkdir()
    secret = evil_dir / "secret.txt"
    secret.write_text("must never be served", encoding="utf-8")

    monkeypatch.setattr(main_module, "_WEB_DIR", str(web_dir))
    monkeypatch.setattr(main_module, "_INDEX", str(index))
    return {"web_dir": web_dir, "index": index, "asset": asset, "secret": secret}


def _served_path(response) -> str:
    return os.path.abspath(str(response.path))


async def test_sibling_dir_traversal_serves_index_not_sibling_file(web_root):
    # Pre-fix, `os.path.normpath` collapsed this to <tmp>/webdist-evil/secret.txt,
    # which `startswith(_WEB_DIR)` accepted: the sibling file leaked out. The
    # handler must fall back to the SPA shell instead.
    resp = await main_module.spa_fallback("../webdist-evil/secret.txt")
    assert _served_path(resp) == os.path.abspath(str(web_root["index"]))
    assert _served_path(resp) != os.path.abspath(str(web_root["secret"]))


async def test_sibling_dir_traversal_with_redundant_segments_serves_index(web_root):
    # Same escape spelled with interior "./" segments: normpath still resolves
    # it to the sibling directory, so the separator check has to hold here too.
    resp = await main_module.spa_fallback("assets/../../webdist-evil/secret.txt")
    assert _served_path(resp) == os.path.abspath(str(web_root["index"]))


async def test_real_asset_inside_web_dir_is_served(web_root):
    resp = await main_module.spa_fallback("assets/app.js")
    assert _served_path(resp) == os.path.abspath(str(web_root["asset"]))


async def test_index_html_itself_is_still_served_directly(web_root):
    # The allowed-set is `candidate == _INDEX or candidate.startswith(_WEB_DIR + sep)`;
    # the exact-index branch must keep working rather than 404 or double-serve.
    resp = await main_module.spa_fallback("index.html")
    assert _served_path(resp) == os.path.abspath(str(web_root["index"]))


async def test_missing_asset_falls_back_to_index(web_root):
    resp = await main_module.spa_fallback("assets/does-not-exist.js")
    assert _served_path(resp) == os.path.abspath(str(web_root["index"]))


async def test_unknown_api_path_returns_404_json_not_spa(web_root):
    # The catch-all must not answer /api/... with index.html + 200: the
    # frontend's get<T>() would parse HTML as JSON and hide the route typo.
    resp = await main_module.spa_fallback("api/does-not-exist")
    assert resp.status_code == 404
    assert json.loads(resp.body) == {"detail": "Not Found"}


async def test_bare_api_path_returns_404_json_not_spa(web_root):
    resp = await main_module.spa_fallback("api")
    assert resp.status_code == 404
    assert json.loads(resp.body) == {"detail": "Not Found"}


async def test_api_prefixed_client_route_still_serves_index(web_root):
    # The guard is exactly "api" / "api/...": a client route that merely
    # starts with the same letters is still SPA territory.
    resp = await main_module.spa_fallback("apiary")
    assert _served_path(resp) == os.path.abspath(str(web_root["index"]))
