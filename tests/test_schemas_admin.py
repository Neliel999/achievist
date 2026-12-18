"""
Contract tests for the admin enrichment response models
(app/schemas/admin.py). DB-free, like the users/summary model tests: they
pin the wire contract directly (#96).
"""

import pytest
from pydantic import ValidationError

from app.schemas.admin import (
    ExophaseImportIconsResponse,
    HltbTestResult,
    SgdbSearchResponse,
    SgdbSearchResult,
)
from app.schemas.common import StatusOk, SyncTriggerResponse


def test_hltb_test_result_shape():
    r = HltbTestResult(
        name="Halo 3",
        searched="Halo 3",
        matched="Halo 3",
        similarity=0.97,
        main_story=8.5,
        main_extra=12.0,
        completionist=20.25,
    )
    assert r.model_dump() == {
        "name": "Halo 3",
        "searched": "Halo 3",
        "matched": "Halo 3",
        "similarity": 0.97,
        "main_story": 8.5,
        "main_extra": 12.0,
        "completionist": 20.25,
    }


def test_hltb_test_result_null_times_stay_null():
    # howlongtobeatpy leaves the completion times None when the upstream JSON
    # lacks the comp_* keys, and reads game_name with .get(), so all four can
    # be null upstream
    r = HltbTestResult.model_validate({
        "name": "Game",
        "searched": "Game",
        "matched": None,
        "similarity": 0,
        "main_story": None,
        "main_extra": None,
        "completionist": None,
    })
    dumped = r.model_dump()
    assert dumped["matched"] is None
    assert dumped["main_story"] is None
    assert dumped["main_extra"] is None
    assert dumped["completionist"] is None
    # the library's None-guard returns int 0 — normalized to a float
    assert dumped["similarity"] == 0.0
    assert isinstance(dumped["similarity"], float)


def test_hltb_test_result_drops_unknown_keys():
    r = HltbTestResult.model_validate({
        "name": "n",
        "searched": "s",
        "matched": "m",
        "similarity": 1,
        "main_story": 1,
        "main_extra": 2,
        "completionist": 3,
        "game_id": 99,
        "json_content": {"raw": True},
    })
    assert set(r.model_dump()) == set(HltbTestResult.model_fields)


def test_exophase_import_icons_response_shape():
    r = ExophaseImportIconsResponse(
        game_name="Halo 3",
        achievements_found=50,
        icons_updated=12,
        achievements_created=3,
    )
    assert r.model_dump() == {
        "game_name": "Halo 3",
        "achievements_found": 50,
        "icons_updated": 12,
        "achievements_created": 3,
    }


def test_sgdb_search_response_shape():
    resp = SgdbSearchResponse.model_validate({
        "games": [
            {
                "id": 7,
                "name": "Halo 3",
                "heroes": ["https://cdn/hero.png"],
                "grids": ["https://cdn/grid.png"],
                "verticals": ["https://cdn/vert.png"],
                "icons": ["https://cdn/icon.png"],
            },
            {"id": 1234, "name": "Game ID 1234", "heroes": [], "grids": [], "verticals": [], "icons": []},
        ]
    })
    assert resp.games[0].heroes == ["https://cdn/hero.png"]
    assert resp.games[1].name == "Game ID 1234"
    # the handler always sends the games key, so it is required here even
    # though the TS interface (SgdbSearchResponse.games?) marks it optional
    with pytest.raises(ValidationError):
        SgdbSearchResponse.model_validate({})


def test_sgdb_search_result_requires_all_four_art_buckets():
    with pytest.raises(ValidationError):
        SgdbSearchResult.model_validate({"id": 1, "name": "x", "heroes": [], "grids": [], "verticals": []})


def test_refresh_and_art_ack_shapes():
    assert SyncTriggerResponse.model_validate({"status": "started"}).status == "started"
    assert StatusOk.model_validate({"status": "ok"}).status == "ok"
    with pytest.raises(ValidationError):
        SyncTriggerResponse.model_validate({"status": "ok"})
    with pytest.raises(ValidationError):
        StatusOk.model_validate({"status": "started"})
