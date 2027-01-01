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

_BASE = "https://retroachievements.org/API"


class RetroAchievementsPlatform(Platform):
    KEY = "retroachievements"
    LABEL = "RetroAchievements"
    IGDB_PLATFORM_IDS = ()  # many old platforms — don't filter
    CONNECT_FIELDS = [
        {"name": "username", "label": "Your RA Username", "type": "text", "required": True,
         "help": "The account whose API key you're using."},
        {"name": "api_key", "label": "API Key", "type": "password", "required": True, "secret": True,
         "help": "Settings → Keys on retroachievements.org"},
        {"name": "external_id", "label": "Target User", "type": "text", "required": False,
         "help": "Whose record to pull. Leave blank to use your own username."},
    ]

    async def external_id_for(self, account: dict) -> str:
        # Whose record to pull: the connect form's Target User, else the
        # API-key owner's own username.
        return account["external_id"] or self.cred(account, "username", config.RA_USERNAME)

    async def fetch(self, account: dict, known: KnownSyncState,
                    progress: ProgressReporter) -> SyncResult:
        ra_user = self.cred(account, "username", config.RA_USERNAME)
        username = await self.external_id_for(account)
        key = self.cred(account, "api_key", config.RA_API_KEY)
        delay = config.REQUEST_DELAY_SECONDS
        auth = {"z": ra_user, "y": key}
        result = SyncResult(games=[])

        async with make_client() as client:
            resp = await client.get(
                f"{_BASE}/API_GetUserCompletionProgress.php",
                params={**auth, "u": username, "c": 500, "o": 0},
            )
            resp.raise_for_status()
            data = resp.json()
            games = data.get("Results", [])

            for game in games:
                progress.inc("games_seen")
                ra_id = str(game["GameID"])
                name = game.get("Title", f"Game {ra_id}")
                icon_path = game.get("ImageIcon", "")
                icon_url = f"https://retroachievements.org{icon_path}" if icon_path else None
                earned = int(game.get("NumAwardedToUser", 0))
                total = int(game.get("MaxPossible", 0))

                synced = SyncedGame(
                    platform_app_id=ra_id, name=name, icon_url=icon_url,
                    total_achievements=total, earned=earned,
                )
                result.games.append(synced)

                # Skip detail fetch if earned count hasn't changed
                cached = known.earned_counts.get(ra_id)
                if cached and cached["earned"] == earned:
                    continue

                # Per-achievement detail
                await asyncio.sleep(delay)
                detail_resp = await client.get(
                    f"{_BASE}/API_GetGameInfoAndUserProgress.php",
                    params={**auth, "g": ra_id, "u": username},
                )
                if detail_resp.status_code != 200:
                    continue

                detail = detail_resp.json()
                for ach_id_str, ach in detail.get("Achievements", {}).items():
                    progress.inc("achievements_synced")
                    unlocked_at = None
                    date_earned = ach.get("DateEarned")
                    if date_earned:
                        try:
                            unlocked_at = datetime.strptime(date_earned, "%Y-%m-%d %H:%M:%S").replace(
                                tzinfo=timezone.utc
                            )
                        except ValueError:
                            pass

                    synced.achievements.append(SyncedAchievement(
                        platform_ach_id=ach_id_str,
                        name=ach.get("Title", ""),
                        description=ach.get("Description"),
                        icon_url=f"https://retroachievements.org{ach.get('BadgeName', '')}"
                                 if ach.get("BadgeName") else None,
                        points=int(ach.get("Points", 0)),
                        rarity_pct=float(ach.get("TrueRatio", 0)) or None,
                        unlocked=bool(date_earned),
                        unlocked_at=unlocked_at,
                    ))

        return result
