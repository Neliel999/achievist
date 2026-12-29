"""Sync error strings must never carry a credential into shared state.

A failed sync turns its exception into a message with
``msg = str(exc) or type(exc).__name__``, and httpx's error strings embed the
request URL. Several platforms put their secret in that URL's query string
(Steam syncs with ``?key=<api key>``), so the raw message used to land in the
in-memory progress feed behind ``GET /api/sync/progress`` — filtered to the
caller's own accounts, admins seeing all — in ``linked_accounts.last_error``,
and in ``sync_runs.detail``, which also travels in database dumps.
``app.redact.scrub`` is the single choke point that redacts those values; these
are DB-free tests of it and of the sink wiring in ``SyncService.sync_one_account``.

Every secret below is a throwaway stub.
"""

import httpx

from app import sync
from app.platforms.base import KnownSyncState, SyncResult
from app.redact import scrub
from app.sync import SyncService

_STUB_STEAM_KEY = "STUBSTEAMKEY0123456789"


def test_steam_api_key_query_param_is_redacted():
    msg = (
        "Client error '401 Unauthorized' for url "
        "'https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
        f"?key={_STUB_STEAM_KEY}&steamid=76561198000000000&include_appinfo=1'"
    )

    scrubbed = scrub(msg)

    assert _STUB_STEAM_KEY not in scrubbed
    assert "key=<redacted>" in scrubbed
    # Non-credential params and the surrounding message survive intact, so the
    # error stays diagnosable in the UI.
    assert "steamid=76561198000000000" in scrubbed
    assert "include_appinfo=1" in scrubbed
    assert scrubbed.startswith("Client error '401 Unauthorized' for url 'https://api.steampowered.com/")


def test_every_credential_param_family_is_redacted():
    url = (
        "https://example.invalid/callback"
        "?key=STUB-KEY&token=STUB-TOKEN&api_key=STUB-API-KEY"
        "&access_token=STUB-ACCESS&refresh_token=STUB-REFRESH"
        "&password=STUB-PASSWORD&secret=STUB-SECRET"
        "&steamid=76561198000000000"
    )

    scrubbed = scrub(url)

    for stub in (
        "STUB-KEY",
        "STUB-TOKEN",
        "STUB-API-KEY",
        "STUB-ACCESS",
        "STUB-REFRESH",
        "STUB-PASSWORD",
        "STUB-SECRET",
    ):
        assert stub not in scrubbed
    assert scrubbed.count("<redacted>") == 7
    assert "steamid=76561198000000000" in scrubbed


_STUB_RA_KEY = "STUBRAKEY987654321"


def test_secret_values_are_redacted_regardless_of_param_name():
    """RetroAchievements sends its API key as ?y=<key> — a name no list covers.
    Value-based redaction (the account's own secret values) closes that class."""
    msg = (
        "Client error '401 Unauthorized' for url "
        f"'https://retroachievements.org/API/API_GetUserSummary.php?z=stubuser&y={_STUB_RA_KEY}&u=stubuser'"
    )

    scrubbed = scrub(msg, _STUB_RA_KEY)

    assert _STUB_RA_KEY not in scrubbed
    assert "y=<redacted>" in scrubbed
    # Non-credential params survive.
    assert "z=stubuser" in scrubbed
    # Without the value, the unknown param name alone is not redacted — the
    # fallback list is for known names only, by design.
    assert _STUB_RA_KEY in scrub(msg)


def test_compound_and_camelcase_param_names_are_redacted():
    url = (
        "https://example.invalid/oauth"
        "?client_secret=STUB-CS&apiKey=STUB-AK&accessToken=STUB-AT&id_token=STUB-ID"
    )
    scrubbed = scrub(url)
    for stub in ("STUB-CS", "STUB-AK", "STUB-AT", "STUB-ID"):
        assert stub not in scrubbed


def test_ordinary_error_text_is_left_alone():
    for msg in (
        "Sync failed: connect timeout",
        "ReadTimeout",
        "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
        "?steamid=76561198000000000&include_appinfo=1",
        # `monkey` contains "key" but is not a `key=` param: the word boundary
        # keeps ordinary words out of the scrubber.
        "monkey=banana",
        "the code is 42",
    ):
        assert scrub(msg) == msg


def test_type_name_fallback_survives_the_scrubber():
    """Empty-stringifying exceptions fall back to the type name; keep it."""
    assert scrub("HTTPStatusError") == "HTTPStatusError"


def test_empty_string_stays_empty():
    assert scrub("") == ""


async def test_sync_failure_scrubs_all_three_sinks(monkeypatch):
    """The scrub runs once, before the progress dict, last_error and sync_runs."""
    url = (
        "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
        f"?key={_STUB_STEAM_KEY}&steamid=76561198000000000"
    )

    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, request=request)

    class _FailingSteam:
        KEY = "steam"
        SYNC_MAINTENANCE = ()

        async def external_id_for(self, account):
            return account["external_id"]

        async def fetch(self, account, known, progress):
            # Same path a real sync takes: httpx builds the message (and puts
            # the request URL, key included, in it) inside raise_for_status().
            async with httpx.AsyncClient(transport=httpx.MockTransport(unauthorized)) as client:
                response = await client.get(url)
                try:
                    response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    assert _STUB_STEAM_KEY in str(exc), "fixture must reproduce the leak"
                    raise
            return SyncResult(games=[])

    class _Pool:
        def connection(self):
            class _Ctx:
                async def __aenter__(self):
                    return object()

                async def __aexit__(self, *exc_info):
                    return False

            return _Ctx()

    status_calls: list[tuple] = []
    run_calls: list[tuple] = []

    async def fake_start_sync_run(conn, platform, linked_account_id):
        return 7

    async def fake_set_account_status(conn, account_id, status, last_error=None):
        status_calls.append((account_id, status, last_error))

    async def fake_finish_sync_run(conn, run_id, status="ok", detail=None):
        run_calls.append((run_id, status, detail))

    async def fake_upsert_linked_account(conn, user_id, platform, external_id):
        return 1

    async def fake_build_fetch_known(conn, platform, linked_account_id):
        return KnownSyncState()

    async def fake_persist_sync_result(conn, platform, linked_account_id, result, *, dedupe=False):
        return None

    async def fake_set_account_credentials(conn, account_id, credentials):
        return None

    async def fake_delete_other_accounts_for_platform(conn, user_id, platform, keep_external_id):
        return None

    async def fake_repair_legacy_gog_exophase_rows(conn, linked_account_id):
        return None

    monkeypatch.setattr(sync, "start_sync_run", fake_start_sync_run)
    monkeypatch.setattr(sync, "set_account_status", fake_set_account_status)
    monkeypatch.setattr(sync, "finish_sync_run", fake_finish_sync_run)
    monkeypatch.setattr(sync, "upsert_linked_account", fake_upsert_linked_account)
    monkeypatch.setattr(sync, "build_fetch_known", fake_build_fetch_known)
    monkeypatch.setattr(sync, "persist_sync_result", fake_persist_sync_result)
    monkeypatch.setattr(sync, "set_account_credentials", fake_set_account_credentials)
    monkeypatch.setattr(sync, "delete_other_accounts_for_platform", fake_delete_other_accounts_for_platform)
    monkeypatch.setattr(sync, "repair_legacy_gog_exophase_rows", fake_repair_legacy_gog_exophase_rows)
    monkeypatch.setattr(sync, "PLATFORMS", {"steam": _FailingSteam})
    service = SyncService()

    account = {
        "id": 3,
        "user_id": 1,
        "platform": "steam",
        "external_id": "76561198000000000",
        "credentials": {"api_key": _STUB_STEAM_KEY},
    }
    await service.sync_one_account(_Pool(), account)

    progress_entry = service.progress_for({"id": 1, "is_admin": True})["accounts"]["3"]
    progress_error = progress_entry["error"]
    assert _STUB_STEAM_KEY not in progress_error
    assert "key=<redacted>" in progress_error
    assert progress_entry["status"] == "error"

    assert len(status_calls) == 1
    _, status, last_error = status_calls[0]
    assert status == "error"
    assert _STUB_STEAM_KEY not in last_error
    assert "key=<redacted>" in last_error

    assert run_calls == [(7, "error", progress_error)]
    assert _STUB_STEAM_KEY not in run_calls[0][2]
