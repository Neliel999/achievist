import asyncio
import logging

from app import config
from app.http import make_client
from app.platforms.base import KnownSyncState, Platform, ProgressReporter, SyncedAchievement, SyncedGame, SyncResult

log = logging.getLogger(__name__)

_BASE = "https://api.guildwars2.com/v2"
_GAME_ID = "gw2"
_GAME_NAME = "Guild Wars 2"
_GAME_ICON = "https://render.guildwars2.com/file/AB3E265F96FFAA25B9F0909B44CEAF7B28A41826/102532.png"


class GuildWars2Platform(Platform):
    KEY = "guildwars2"
    LABEL = "Guild Wars 2"
    EXTERNAL_ID = "gw2"
    CONNECT_FIELDS = [
        {"name": "api_key", "label": "API Key", "type": "password", "required": True, "secret": True,
         "help": "Generate at account.arena.net/applications with the 'progression' scope."},
    ]

    async def fetch(self, account: dict, known: KnownSyncState,
                    progress: ProgressReporter) -> SyncResult:
        api_key = self.cred(account, "api_key", config.GW2_API_KEY)
        delay = config.REQUEST_DELAY_SECONDS

        if not api_key:
            raise RuntimeError("Guild Wars 2 not configured — set GW2_API_KEY")

        headers = {"Authorization": f"Bearer {api_key}"}

        async with make_client() as client:
            # Fetch total achievement count
            resp = await client.get(f"{_BASE}/achievements", headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"GW2 achievements list failed: {resp.status_code}")
            all_ids: list[int] = resp.json()
            total = len(all_ids)

            # Fetch account achievements (only ones with progress)
            await asyncio.sleep(delay)
            acc_resp = await client.get(f"{_BASE}/account/achievements", headers=headers)
            if acc_resp.status_code != 200:
                raise RuntimeError(f"GW2 account achievements failed: {acc_resp.status_code}")
            account_achievements: list[dict] = acc_resp.json()

            earned = sum(1 for a in account_achievements if a.get("done"))
            progressed_ids = [a["id"] for a in account_achievements]

            game = SyncedGame(
                platform_app_id=_GAME_ID, name=_GAME_NAME, icon_url=_GAME_ICON,
                total_achievements=total, earned=earned,
            )
            result = SyncResult(games=[game])
            progress.inc("games_seen")

            cached = known.earned_counts.get(_GAME_ID)
            if cached and cached["earned"] == earned and cached["stored"] >= earned > 0:
                # Nothing changed since last sync — leave stored achievements alone
                return result

            # Fetch details for achievements the user has touched, in batches of 200
            detail_map: dict[int, dict] = {}
            for i in range(0, len(progressed_ids), 200):
                batch = progressed_ids[i:i + 200]
                ids_str = ",".join(str(x) for x in batch)
                await asyncio.sleep(delay)
                det_resp = await client.get(
                    f"{_BASE}/achievements",
                    headers=headers,
                    params={"ids": ids_str, "lang": "en"},
                )
                if det_resp.status_code == 200:
                    for item in det_resp.json():
                        detail_map[item["id"]] = item

            for acc_ach in account_achievements:
                progress.inc("achievements_synced")
                ach_id_gw2 = acc_ach["id"]
                detail = detail_map.get(ach_id_gw2, {})
                name = detail.get("name") or f"Achievement {ach_id_gw2}"
                description = detail.get("requirement") or detail.get("description") or None
                icon = detail.get("icon") or None
                done = bool(acc_ach.get("done"))

                game.achievements.append(SyncedAchievement(
                    platform_ach_id=str(ach_id_gw2),
                    name=name,
                    description=description,
                    icon_url=icon,
                    unlocked=done,
                ))

        return result
