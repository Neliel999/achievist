import { accountsApi } from "./accounts";
import { achievementsApi } from "./achievements";
import { activityApi } from "./activity";
import { artApi } from "./art";
import { authApi } from "./auth";
import { backupsApi } from "./backups";
import { diagnosticsApi } from "./diagnostics";
import { gamesApi } from "./games";
import { leaderboardApi } from "./leaderboard";
import { milestonesApi } from "./milestones";
import { profileApi } from "./profile";
import { serviceAuthApi } from "./serviceAuth";
import { statsApi } from "./stats";
import { syncApi } from "./sync";
import { usersApi } from "./users";

export { ApiError, onUnauthorized } from "./client";
export { onProfileUpdated } from "./profile";
export type { AchievementSearchQuery } from "./achievements";
export type { GamesQuery } from "./games";

/**
 * The single API surface: every page calls `api.<method>(...)` through the
 * barrel in src/api.ts. Each domain module contributes its endpoints; method
 * names are unique across domains, so the spread is collision-free.
 */
export const api = {
  ...authApi,
  ...usersApi,
  ...profileApi,
  ...statsApi,
  ...leaderboardApi,
  ...gamesApi,
  ...accountsApi,
  ...serviceAuthApi,
  ...activityApi,
  ...syncApi,
  ...backupsApi,
  ...diagnosticsApi,
  ...artApi,
  ...milestonesApi,
  ...achievementsApi,
};
