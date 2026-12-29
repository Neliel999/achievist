from app import config
from app.platforms.base import KnownSyncState, Platform, ProgressReporter, SyncResult
from app.platforms.exophase import CONNECT_FIELDS, ExophaseService


class EAPlatform(Platform):
    KEY = "ea"
    LABEL = "EA App"
    # EA has no reachable achievements API of its own — its unofficial GraphQL
    # backend has introspection disabled and rejects reconstructed queries
    # with no diagnostic detail, a dead end. Exophase has already done that
    # reverse engineering and exposes it through a public per-player API.
    # Each family member can supply their own Exophase login, or fall back
    # to the server's shared EXOPHASE_PLAYER_ID/EXOPHASE_ACCESS_TOKEN env vars.
    EXTERNAL_ID = "ea"
    CONNECT_FIELDS = CONNECT_FIELDS
    SYNC_MAINTENANCE = ("replace_other_accounts", "dedupe_achievements")

    async def fetch(self, account: dict, known: KnownSyncState,
                    progress: ProgressReporter) -> SyncResult:
        player_id = self.cred(account, "exophase_player_id", config.EXOPHASE_PLAYER_ID)
        access_token = self.cred(account, "exophase_access_token", config.EXOPHASE_ACCESS_TOKEN)
        service = ExophaseService(player_id, access_token, "origin")
        return await service.fetch_environment("ea", account, known, progress)
