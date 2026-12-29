---
name: platform-sync
description: Contract for adding or fixing a platform sync module in app/platforms/ — Platform ABC, PLATFORMS registry, connect-schema rules, per-platform tests, stub-credentials-only rule.
---

# Contract (app/platforms/base.py) — the #102 fetch() shape
- Subclass `Platform`; set `KEY` (must equal its registry key), `LABEL`
  (non-empty), `AUTH_TYPE` (`form` or `oauth`), `CONNECT_FIELDS`, and
  `EXTERNAL_ID` for fixed-identity platforms (gw2, xbox, ubisoft).
- `CONNECT_FIELDS` entries: `{"name", "label", "type": text|password|select,
  "required", "help"?, "secret"?}`; `select` fields need `options`. The field
  named `external_id` becomes the account's unique id. `connect_schema()`
  serializes all of this for the ConnectModal.
- Implement `async def fetch(self, account: dict, known: KnownSyncState,
  progress: ProgressReporter) -> SyncResult` — pull data from the platform
  and RETURN it; never touch the database (no `app.db` imports in a platform
  module — enforced). Map onto `SyncedGame`/`SyncedAchievement` (incl. the
  platform-specific columns store_id/xbox_pfn/is_360/psn_console/gog_client_id,
  playtime_minutes, last_played_at); an empty `achievements` list on a game
  means "unchanged since last sync — leave stored rows alone"; put games that
  left the library in `SyncResult.removed_platform_app_ids`, rotated OAuth
  tokens in `SyncResult.credentials`. Use `self.cred(account, key, default)`
  for credentials and `progress.inc("games_seen"|"achievements_synced")` for
  progress. Use `known.earned_counts` (and psn/gog extras) for the
  skip-unchanged optimization.
- Identity: override `async def external_id_for(self, account) -> str` only
  when the linked-account key derives from credentials (retroachievements,
  wargaming) or needs IO (xbox: XUID via token exchange — cache the tokens
  for fetch() on the instance like xbox.py does). Default returns
  `account["external_id"]`.
- Maintenance writes are declared, not coded: `SYNC_MAINTENANCE` with names
  from `SYNC_MAINTENANCE_ACTIONS` (replace_other_accounts,
  repair_legacy_gog_rows, dedupe_achievements) — `app/sync.py::
  run_platform_sync` maps them to repository calls.
- Persistence lives in the sync layer: `app/sync.py::run_platform_sync`
  (identity → maintenance → `build_fetch_known` → fetch →
  `app/db/repositories/sync.py::persist_sync_result`).
- Register the class in `app/platforms/__init__.py` `PLATFORMS` dict.


# Enforcement and tests
- `tests/test_platforms_registry.py` parametrizes over PLATFORMS and fails on
  any contract violation — run it for every platform change.
- Add/extend `tests/test_<key>.py` with STUB credentials only. Real NPSSO /
  Steam keys / XBOX_CLIENT_ID never enter tests, CI, or git (AGENTS.md).
- HTTP via `make_client()` (app/http.py — the single client factory); respect
  `config.REQUEST_DELAY_SECONDS` between external calls.
- External endpoints change (see the PSN patch ac51b66 for the pattern:
  host migration, fallback lookups, title-level trophy detail) — when an
  upstream API 403s/404s, check for a working alternative endpoint before
  redesigning.
