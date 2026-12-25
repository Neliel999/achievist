import asyncio
from datetime import datetime, timezone

from app import config
from app.db.repositories.accounts import upsert_linked_account
from app.db.repositories.achievements import get_earned_counts, upsert_achievement, upsert_user_achievement
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.http import make_client
from app.platforms.base import Platform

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

    async def sync(self, account: dict, conn) -> None:
        steam_id = account["external_id"]
        key = self.cred(account, "api_key", config.STEAM_API_KEY)
        delay = config.REQUEST_DELAY_SECONDS

        linked_id = await upsert_linked_account(conn, account["user_id"], "steam", steam_id)
        earned_cache = await get_earned_counts(conn, linked_id)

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
                self._inc("games_seen")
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
                    pg_id = await upsert_platform_game(
                        conn, "steam", app_id, name, icon_url, 0
                    )
                    await upsert_user_game(conn, linked_id, pg_id, playtime, 0, 0, last_played)
                    continue

                ach_data = ach_resp.json().get("playerstats", {})
                if not ach_data.get("success"):
                    pg_id = await upsert_platform_game(conn, "steam", app_id, name, icon_url, 0)
                    await upsert_user_game(conn, linked_id, pg_id, playtime, 0, 0, last_played)
                    continue

                achievements = ach_data.get("achievements", [])
                total = len(achievements)
                earned = sum(1 for a in achievements if a.get("achieved"))

                pg_id = await upsert_platform_game(
                    conn, "steam", app_id, name, icon_url, total
                )
                await upsert_user_game(
                    conn, linked_id, pg_id, playtime, earned, total, last_played
                )

                # Skip detail fetch if earned count hasn't changed
                cached = earned_cache.get(app_id)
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
                    self._inc("achievements_synced")
                    api_name = ach["apiname"]
                    schema = schema_map.get(api_name, {})
                    ach_id = await upsert_achievement(
                        conn,
                        pg_id,
                        api_name,
                        schema.get("displayName") or api_name,
                        schema.get("description"),
                        schema.get("icon"),
                        None,
                        global_map.get(api_name),
                    )
                    unlocked_at = None
                    if ach.get("unlocktime"):
                        unlocked_at = datetime.fromtimestamp(ach["unlocktime"], tz=timezone.utc)
                    await upsert_user_achievement(
                        conn, linked_id, ach_id, bool(ach.get("achieved")), unlocked_at
                    )
