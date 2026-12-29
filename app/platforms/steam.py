import asyncio
from datetime import datetime, timezone

from app import config
from app.http import make_client
from app.platforms.base import (
    KnownSyncState,
    Platform,
    ProgressReporter,
    SyncedAchievement,
    SyncedGame,
    SyncResult,
)

_BASE = "https://api.steampowered.com"


class SteamPlatform(Platform):
    KEY = "steam"
    LABEL = "Steam"
    GUIDE_SITE = "truesteamachievements.com"
    IGDB_PLATFORM_IDS = (6,)  # PC (Windows)
    CONNECT_FIELDS = [
        {"name": "external_id", "label": "SteamID64", "type": "text", "required": True,
         "help": "Your 64-bit SteamID (the long number, e.g. 7656119…). Find it at steamid.io."},
        {"name": "api_key", "label": "API Key", "type": "password", "required": True, "secret": True,
         "help": "Get one at steamcommunity.com/dev/apikey"},
    ]

    async def fetch(self, account: dict, known: KnownSyncState,
                    progress: ProgressReporter) -> SyncResult:
        steam_id = account["external_id"]
        key = self.cred(account, "api_key", config.STEAM_API_KEY)
        delay = config.REQUEST_DELAY_SECONDS
        result = SyncResult(games=[])

        async with make_client() as client:
            resp = await client.get(
                f"{_BASE}/IPlayerService/GetOwnedGames/v1/",
                params={
                    "key": key,
                    "steamid": steam_id,
                    "include_appinfo": 1,
                    "include_played_free_games": 1,
                },
            )
            resp.raise_for_status()
            games = resp.json().get("response", {}).get("games", [])

            for game in games:
                progress.inc("games_seen")
                app_id = str(game["appid"])
                name = game.get("name", f"App {app_id}")
                icon_hash = game.get("img_icon_url", "")
                icon_url = (
                    f"https://media.steampowered.com/steamcommunity/public/images/apps/{app_id}/{icon_hash}.jpg"
                    if icon_hash else None
                )
                playtime = game.get("playtime_forever", 0)
                last_played_ts = game.get("rtime_last_played")
                last_played = (
                    datetime.fromtimestamp(last_played_ts, tz=timezone.utc)
                    if last_played_ts else None
                )

                await asyncio.sleep(delay)
                ach_resp = await client.get(
                    f"{_BASE}/ISteamUserStats/GetPlayerAchievements/v1/",
                    params={"key": key, "steamid": steam_id, "appid": app_id, "l": "en"},
                )

                if ach_resp.status_code != 200:
                    result.games.append(SyncedGame(
                        platform_app_id=app_id, name=name, icon_url=icon_url,
                        total_achievements=0, earned=0,
                        playtime_minutes=playtime, last_played_at=last_played,
                    ))
                    continue

                ach_data = ach_resp.json().get("playerstats", {})
                if not ach_data.get("success"):
                    result.games.append(SyncedGame(
                        platform_app_id=app_id, name=name, icon_url=icon_url,
                        total_achievements=0, earned=0,
                        playtime_minutes=playtime, last_played_at=last_played,
                    ))
                    continue

                achievements = ach_data.get("achievements", [])
                total = len(achievements)
                earned = sum(1 for a in achievements if a.get("achieved"))

                synced = SyncedGame(
                    platform_app_id=app_id, name=name, icon_url=icon_url,
                    total_achievements=total, earned=earned,
                    playtime_minutes=playtime, last_played_at=last_played,
                )
                result.games.append(synced)

                # Skip detail fetch if earned count hasn't changed
                cached = known.earned_counts.get(app_id)
                if cached and cached["earned"] == earned:
                    continue

                await asyncio.sleep(delay)
                schema_resp = await client.get(
                    f"{_BASE}/ISteamUserStats/GetSchemaForGame/v2/",
                    params={"key": key, "appid": app_id, "l": "en"},
                )
                schema_map: dict[str, dict] = {}
                if schema_resp.status_code == 200:
                    for sa in (
                        schema_resp.json()
                        .get("game", {})
                        .get("availableGameStats", {})
                        .get("achievements", [])
                    ):
                        schema_map[sa["name"]] = sa

                global_map: dict[str, float] = {}
                await asyncio.sleep(delay)
                global_resp = await client.get(
                    f"{_BASE}/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
                    params={"gameid": app_id},
                )
                if global_resp.status_code == 200:
                    for ga in global_resp.json().get("achievementpercentages", {}).get("achievements", []):
                        global_map[ga["name"]] = ga["percent"]

                for ach in achievements:
                    progress.inc("achievements_synced")
                    api_name = ach["apiname"]
                    schema = schema_map.get(api_name, {})
                    unlocked_at = None
                    if ach.get("unlocktime"):
                        unlocked_at = datetime.fromtimestamp(ach["unlocktime"], tz=timezone.utc)
                    synced.achievements.append(SyncedAchievement(
                        platform_ach_id=api_name,
                        name=schema.get("displayName") or api_name,
                        description=schema.get("description"),
                        icon_url=schema.get("icon"),
                        rarity_pct=global_map.get(api_name),
                        unlocked=bool(ach.get("achieved")),
                        unlocked_at=unlocked_at,
                    ))

        return result
