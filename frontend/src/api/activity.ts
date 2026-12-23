import type { Activity, FamilyActivityResponse, RecentUnlocksResponse } from "../types";
import { get } from "./client";

export const activityApi = {
  activity: () => get<Activity>("/api/activity"),

  // Achievement-unlock notification feed
  recentUnlocks: (since: string) =>
    get<RecentUnlocksResponse>(`/api/unlocks/recent?since=${encodeURIComponent(since)}`),
  familyActivity: (since: string) =>
    get<FamilyActivityResponse>(`/api/activity/family?since=${encodeURIComponent(since)}`),
};
