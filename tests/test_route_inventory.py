"""
Route inventory contract test.

Freezes the exact API surface — path, methods, handler name, in registration
order — so the main.py -> routers/ + sync/jobs + db-package refactor cannot
silently drop, rename, re-method or reorder a route. Registration order is
part of the contract: /api/games/{platform_game_id} only matches after
/api/games/group because it is declared later.

If a change to this list is intentional, update EXPECTED_ROUTES deliberately
in the same PR that changes the routes.
"""

from fastapi.routing import APIRoute

from app.main import app

EXPECTED_ROUTES: list[tuple[str, str, str]] = [
    ('/api/auth/status', 'GET', 'auth_status'),
    ('/api/auth/setup', 'POST', 'auth_setup'),
    ('/api/auth/login', 'POST', 'auth_login'),
    ('/api/auth/logout', 'POST', 'auth_logout'),
    ('/api/users', 'GET', 'list_users'),
    ('/api/users', 'POST', 'create_user_account'),
    ('/api/users/{user_id}', 'DELETE', 'delete_user_account'),
    ('/api/profile', 'GET', 'get_profile'),
    ('/api/profile', 'PUT', 'update_profile'),
    ('/api/leaderboard', 'GET', 'leaderboard'),
    ('/api/leaderboard/games', 'GET', 'leaderboard_games'),
    ('/api/leaderboard/games/{platform_game_id}/compare', 'GET', 'compare_game_achievements'),
    ('/api/summary', 'GET', 'summary'),
    ('/api/games', 'GET', 'games'),
    ('/api/psn/consoles', 'GET', 'psn_consoles'),
    ('/api/achievements/search', 'GET', 'achievements_search'),
    ('/api/games/group', 'POST', 'group_games_endpoint'),
    ('/api/games/ungroup', 'POST', 'ungroup_games_endpoint'),
    ('/api/games/grouping-suggestions', 'GET', 'grouping_suggestions'),
    ('/api/games/grouping-suggestions/dismiss', 'POST', 'dismiss_grouping_suggestion'),
    ('/api/games/{platform_game_id}', 'GET', 'game_detail'),
    ('/api/statistics', 'GET', 'statistics'),
    ('/api/milestones', 'GET', 'milestones'),
    ('/api/chase-list', 'GET', 'chase_list'),
    ('/api/activity', 'GET', 'activity'),
    ('/api/statistics/platform/{platform}', 'GET', 'statistics_platform'),
    ('/api/games/{platform_game_id}/refresh-guide-links', 'POST', 'refresh_guide_links'),
    ('/api/games/{platform_game_id}/achievements', 'GET', 'game_achievements'),
    ('/api/hltb-test', 'GET', 'hltb_test'),
    ('/api/exophase-origin-debug', 'GET', 'exophase_origin_debug'),
    ('/api/exophase-match-debug', 'GET', 'exophase_match_debug'),
    ('/api/exophase-page-debug', 'GET', 'exophase_page_debug'),
    ('/api/exophase-refresh', 'POST', 'exophase_refresh'),
    ('/api/exophase-import-icons', 'POST', 'exophase_import_icons'),
    ('/api/games/{platform_game_id}/import-exophase-catalog', 'POST', 'import_exophase_catalog'),
    ('/api/hltb-refresh', 'POST', 'hltb_refresh'),
    ('/api/igdb-refresh', 'POST', 'igdb_refresh'),
    ('/api/sgdb-refresh', 'POST', 'sgdb_refresh'),
    ('/api/sgdb-search', 'GET', 'sgdb_search'),
    ('/api/sgdb-set', 'POST', 'sgdb_set'),
    ('/api/art-set', 'POST', 'art_set'),
    ('/api/sync/progress', 'GET', 'sync_progress'),
    ('/api/unlocks/recent', 'GET', 'recent_unlocks'),
    ('/api/activity/family', 'GET', 'family_activity'),
    ('/api/sync', 'POST', 'trigger_sync'),
    ('/api/backups', 'GET', 'get_backups'),
    ('/api/backups', 'POST', 'create_backup_now'),
    ('/api/backups/{filename}', 'GET', 'download_backup'),
    ('/api/backups/{filename}', 'DELETE', 'remove_backup'),
    ('/api/export', 'GET', 'export_my_data'),
    ('/api/platforms', 'GET', 'list_platforms'),
    ('/api/accounts', 'GET', 'list_accounts'),
    ('/api/accounts', 'POST', 'connect_account'),
    ('/api/accounts/{account_id}', 'DELETE', 'disconnect_account'),
    ('/api/accounts/{account_id}/sync', 'POST', 'sync_account'),
    ('/api/xbox-dedup', 'POST', 'xbox_dedup'),
    ('/api/xbox-dedup-games', 'POST', 'xbox_dedup_games'),
    ('/api/psn-service-status', 'GET', 'psn_service_status'),
    ('/api/psn-service-ticket', 'POST', 'psn_service_ticket'),
    ('/api/xbox-service-status', 'GET', 'xbox_service_status'),
    ('/api/xbox-setup', 'GET', 'xbox_setup'),
    ('/api/xbox-setup-poll', 'GET', 'xbox_setup_poll'),
    ('/api/gog-setup', 'GET', 'gog_setup'),
    ('/api/gog-setup', 'POST', 'gog_setup_submit'),
    ('/api/xbox-360-debug', 'GET', 'xbox_360_debug'),
    ('/api/exophase-debug', 'GET', 'exophase_debug'),
    ('/api/img', 'GET', 'proxy_image'),
    ('/{full_path:path}', 'GET', 'spa_fallback'),
]


def _inventory() -> list[tuple[str, str, str]]:
    return [
        (r.path, ",".join(sorted(r.methods)), r.name)
        for r in app.routes
        if isinstance(r, APIRoute)
    ]


def test_route_inventory_is_unchanged():
    assert _inventory() == EXPECTED_ROUTES
