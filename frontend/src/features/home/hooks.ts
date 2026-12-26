import { useQuery } from "@tanstack/react-query";
import { api } from "../../api";
import type { GamesQuery } from "../../api";

export interface QuickWinItem {
  platform_game_id: number;
  name: string;
  platform: string;
  icon_url: string | null;
  earned_achievements: number;
  total_achievements: number;
  completion_pct: number;
  remaining: number;
}

// Exact params object, reused as the query key so the cache entry is tied to
// the request the page actually makes.
const QUICK_WINS_QUERY: GamesQuery = {
  sort: "completion",
  completion: "in_progress",
  page_size: 200,
};

export function useMilestones() {
  return useQuery({ queryKey: ["milestones"], queryFn: () => api.milestones() });
}

export function useChaseList() {
  return useQuery({ queryKey: ["chase-list"], queryFn: () => api.chaseList() });
}

export function useQuickWins() {
  return useQuery({
    queryKey: ["games", QUICK_WINS_QUERY],
    queryFn: () => api.games(QUICK_WINS_QUERY),
    select: (res): QuickWinItem[] =>
      res.games
        .flatMap((g) => (g.type === "deck" ? g.members : [g]))
        .map((g) => ({
          platform_game_id: g.platform_game_id,
          name: g.name,
          platform: g.platform,
          icon_url: g.icon_url,
          earned_achievements: g.earned_achievements,
          total_achievements: g.total_achievements,
          completion_pct: g.completion_pct,
          remaining: g.total_achievements - g.earned_achievements,
        }))
        .sort((a, b) => a.remaining - b.remaining)
        .slice(0, 8),
  });
}
