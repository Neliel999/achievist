import { useQuery } from "@tanstack/react-query";
import { api } from "../../api";

export type LeaderboardQueryParams = {
  platform?: string;
  window?: string;
};

/** Leaderboard entries for the selected platform/window filter. */
export function useLeaderboard(params: LeaderboardQueryParams) {
  return useQuery({
    queryKey: ["leaderboard", params],
    queryFn: () => api.leaderboard(params),
  });
}

/** Games the family has in common. Shared key so all consumers agree. */
export function useSharedGames() {
  return useQuery({
    queryKey: ["shared-games"],
    queryFn: () => api.sharedGames(),
  });
}

/** Achievement comparison for one platform game, keyed by its id. */
export function useCompareGame(platformGameId: number) {
  return useQuery({
    queryKey: ["compare-game", platformGameId],
    queryFn: () => api.compareGame(platformGameId),
  });
}
