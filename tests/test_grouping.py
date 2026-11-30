"""
Tests for app/grouping.py — the pure rules behind merged deck progress. No
database: the functions take plain rows, so every rule is exercised directly.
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
