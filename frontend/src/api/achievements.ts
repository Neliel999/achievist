import type { AchievementSearchResponse } from "../types";
import { get } from "./client";

export interface AchievementSearchQuery {
  q?: string;
  rarity?: string;
  platform?: string;
  unlocked?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}

export const achievementsApi = {
  searchAchievements: (q: AchievementSearchQuery) => {
    const params = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
    });
    return get<AchievementSearchResponse>(`/api/achievements/search?${params.toString()}`);
  },
};
