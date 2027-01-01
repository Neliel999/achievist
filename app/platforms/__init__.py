from app.platforms.steam import SteamPlatform
from app.platforms.retroachievements import RetroAchievementsPlatform
from app.platforms.xbox import XboxPlatform
from app.platforms.wargaming import WargamingPlatform
from app.platforms.guildwars2 import GuildWars2Platform
from app.platforms.ubisoft import UbisoftPlatform
from app.platforms.epic import EpicPlatform
from app.platforms.psn import PSNPlatform
from app.platforms.ea import EAPlatform
from app.platforms.googleplay import GooglePlayPlatform
from app.platforms.gog import GOGPlatform
from app.platforms.roblox import RobloxPlatform

from app.platforms.base import SYNC_MAINTENANCE_ACTIONS, Platform


def validate_platform_maintenance(platforms: dict[str, type[Platform]]) -> None:
    """Fail at import time on any undeclared SYNC_MAINTENANCE action.

    A typo in a platform's declaration must break startup instead of every
    account sync raising for that platform later.
    """
    for key, cls in platforms.items():
        unknown = set(cls.SYNC_MAINTENANCE) - SYNC_MAINTENANCE_ACTIONS
        if unknown:
            raise RuntimeError(
                f"{cls.__name__} ({key!r}).SYNC_MAINTENANCE has unknown action(s) "
                f"{sorted(unknown)}; known actions: {sorted(SYNC_MAINTENANCE_ACTIONS)}"
            )


PLATFORMS = {
    "steam": SteamPlatform,
    "retroachievements": RetroAchievementsPlatform,
    "xbox": XboxPlatform,
    "wargaming": WargamingPlatform,
    "guildwars2": GuildWars2Platform,
    "ubisoft": UbisoftPlatform,
    "epic": EpicPlatform,
    "psn": PSNPlatform,
    "ea": EAPlatform,
    "googleplay": GooglePlayPlatform,
    "gog": GOGPlatform,
    "roblox": RobloxPlatform,
}

validate_platform_maintenance(PLATFORMS)
