"""
Tests for app/grouping.py — the pure rules behind merged deck progress and
grouping suggestions. No database: the functions take plain rows, so every
rule is exercised directly.
"""

from app import grouping


def test_normalize_achievement_folds_case_accents_and_punctuation():
    assert grouping.normalize_achievement("Déjà Vu: 100%!") == "dejavu100"
    assert grouping.normalize_achievement("deja vu 100") == "dejavu100"
    assert grouping.normalize_achievement(None) == ""


def test_merge_progress_counts_a_shared_achievement_once_earned_anywhere():
    rows = [
        {"gkey": 1, "platform_game_id": 10, "achievement_id": 1, "name": "Dedication", "unlocked": True},
        {"gkey": 1, "platform_game_id": 10, "achievement_id": 2, "name": "Only X", "unlocked": False},
        {"gkey": 1, "platform_game_id": 20, "achievement_id": 3, "name": "Dedication", "unlocked": False},
    ]
    assert grouping.merge_progress(rows) == {1: {"earned": 1, "total": 2, "pct": 50.0}}


def test_merge_progress_keeps_nameless_achievements_apart():
    rows = [
        {"gkey": 1, "platform_game_id": 10, "achievement_id": 1, "name": None, "unlocked": True},
        {"gkey": 1, "platform_game_id": 20, "achievement_id": 2, "name": "", "unlocked": False},
    ]
    assert grouping.merge_progress(rows) == {1: {"earned": 1, "total": 2, "pct": 50.0}}


def test_merge_progress_of_nothing_is_empty():
    assert grouping.merge_progress([]) == {}


def test_normalize_title_strips_edition_and_region_markers():
    assert grouping.normalize_title("Catherine: Full Body") == "catherine full body"
    assert grouping.normalize_title("Hades Deluxe Edition") == "hades"
    assert grouping.normalize_title("Catherine (Japan)") == "catherine"
    assert grouping.normalize_title("Hades II — Nintendo Switch") == "hades ii"
    assert grouping.normalize_title("World of Warcraft") == "world of warcraft"


def test_normalize_title_keeps_numbered_sequels_apart():
    assert grouping.normalize_title("Grand Theft Auto V") != grouping.normalize_title("Grand Theft Auto IV")


def _row(pid, name, igdb_id=None, canonical_game_id=None, aliases=()):
    return {
        "platform_game_id": pid,
        "name": name,
        "igdb_id": igdb_id,
        "canonical_game_id": canonical_game_id,
        "aliases": list(aliases),
    }


def test_suggestions_link_entries_that_matched_the_same_igdb_game():
    rows = [_row(1, "Odd Name", igdb_id=7), _row(2, "Other Name", igdb_id=7), _row(3, "Third", igdb_id=8)]
    assert grouping.build_suggestions(rows, set()) == [[1, 2]]


def test_suggestions_link_equal_normalised_titles():
    rows = [_row(1, "Hades Deluxe"), _row(2, "Hades"), _row(3, "Hades II")]
    assert grouping.build_suggestions(rows, set()) == [[1, 2]]


def test_suggestions_link_a_title_to_an_igdb_alternative_name():
    rows = [_row(1, "Catherine Full Body"), _row(2, "Catherine: Full Body", igdb_id=9, aliases=["Catherine Full Body"])]
    assert grouping.build_suggestions(rows, set()) == [[1, 2]]


def test_dismissed_pairs_are_never_suggested():
    rows = [_row(1, "Hades Deluxe"), _row(2, "Hades")]
    assert grouping.build_suggestions(rows, {(1, 2)}) == []


def test_entries_already_in_one_group_are_not_suggested():
    rows = [_row(1, "A", igdb_id=7, canonical_game_id=5), _row(2, "A", igdb_id=7, canonical_game_id=5)]
    assert grouping.build_suggestions(rows, set()) == []


def test_a_dismissed_pair_splits_an_otherwise_linked_cluster():
    # 1-3 and 2-4 match by title; 1-2 only through the IGDB pair
    rows = [
        _row(1, "One", igdb_id=7),
        _row(2, "Two", igdb_id=7),
        _row(3, "One"),
        _row(4, "Two"),
    ]
    assert grouping.build_suggestions(rows, set()) == [[1, 2, 3, 4]]
    assert grouping.build_suggestions(rows, {(1, 2)}) == [[1, 3], [2, 4]]


def test_chained_matches_form_one_cluster():
    rows = [_row(1, "Hades", igdb_id=7), _row(2, "Hades Deluxe", igdb_id=7), _row(3, "Hades Deluxe Edition")]
    assert grouping.build_suggestions(rows, set()) == [[1, 2, 3]]


def test_too_short_titles_never_match_on_their_own():
    rows = [_row(1, "II"), _row(2, "II")]
    assert grouping.build_suggestions(rows, set()) == []
