import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api";
import type { GamesQuery } from "../../api";
import type { ArtField } from "./ChangeCoverModal";

/** One page of the games library for the exact request params (key ["games", params]). */
export function useGames(params: GamesQuery) {
  return useQuery({
    queryKey: ["games", params],
    queryFn: () => api.games(params),
  });
}

/** PSN console filter options. Only fetched while the PSN platform filter is active. */
export function usePsnConsoles(enabled: boolean) {
  return useQuery({
    queryKey: ["psn-consoles"],
    queryFn: () => api.psnConsoles(),
    enabled,
  });
}

/** Grouping suggestions for the library. Mutations below invalidate ["grouping-suggestions"]. */
export function useGroupingSuggestions() {
  return useQuery({
    queryKey: ["grouping-suggestions"],
    queryFn: () => api.groupingSuggestions(),
  });
}

export function useGroupGames() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (ids: number[]) => api.groupGames(ids),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["games"] });
      void queryClient.invalidateQueries({ queryKey: ["grouping-suggestions"] });
    },
  });
}

export function useUngroupGames() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (ids: number[]) => api.ungroupGames(ids),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["games"] });
      void queryClient.invalidateQueries({ queryKey: ["grouping-suggestions"] });
    },
  });
}

export function useDismissGroupingSuggestion() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (ids: number[]) => api.dismissGroupingSuggestion(ids),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["grouping-suggestions"] });
    },
  });
}

/** Game detail for one platform-game id. Key ["game", id]; achievements nest under it. */
export function useGameDetail(id: number) {
  return useQuery({
    queryKey: ["game", id],
    queryFn: () => api.gameDetail(id),
  });
}

export function useGameAchievements(id: number) {
  return useQuery({
    queryKey: ["game", id, "achievements"],
    queryFn: () => api.gameAchievements(id),
  });
}

export function useRefreshGuideLinks(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.refreshGuideLinks(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["game", id] }),
  });
}

export function useImportExophaseCatalog(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (altTitle?: string) => api.importExophaseCatalog(id, altTitle),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["game", id] });
    },
  });
}

/** SteamGridDB art search for the debounced query (key ["sgdb-search", query]). */
export function useSgdbSearch(query: string) {
  return useQuery({
    queryKey: ["sgdb-search", query],
    queryFn: () => api.sgdbSearch(query),
    enabled: query.trim().length > 0,
  });
}

export function useArtSet() {
  return useMutation({
    mutationFn: ({ gameId, field, url }: { gameId: number; field: ArtField; url: string }) =>
      api.artSet(gameId, field, url),
  });
}
