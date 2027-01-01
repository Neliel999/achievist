import { useMemo } from "react";
import { ApiError } from "../../api";
import { useAccounts } from "../accounts/hooks";
import { useGames, useGroupingSuggestions, usePsnConsoles } from "./hooks";
import type { GamesFilterParams } from "./hooks";
import type { LibraryItem, Summary } from "../../types";
import { itemKey } from "./libraryItems";

const PAGE_SIZE = 24;

/** Server state for the games library plus the filter options derived from it. */
export function useGamesLibrary(filterParams: GamesFilterParams, summary: Summary | null) {
  const gamesQuery = useGames({ ...filterParams, page_size: PAGE_SIZE });
  const accountsQuery = useAccounts();
  const psnConsolesQuery = usePsnConsoles(filterParams.platform === "psn");
  const suggestionsQuery = useGroupingSuggestions();
  const suggestions = suggestionsQuery.data?.suggestions ?? [];

  // useInfiniteQuery owns the ordered, gap-free page list; this only drops an
  // item that appears on more than one page (e.g. a deck straddling a boundary).
  const games = useMemo(() => {
    const seen = new Set<string>();
    const merged: LibraryItem[] = [];
    for (const page of gamesQuery.data?.pages ?? []) {
      for (const item of page.games) {
        const key = itemKey(item);
        if (seen.has(key)) continue;
        seen.add(key);
        merged.push(item);
      }
    }
    return merged;
  }, [gamesQuery.data]);
  const total = gamesQuery.data?.pages[0]?.total ?? 0;
  const loading = gamesQuery.isFetching;
  const initialLoading = gamesQuery.isPending && games.length === 0;
  const hasMore = gamesQuery.hasNextPage;
  const gamesError = gamesQuery.error
    ? gamesQuery.error instanceof ApiError
      ? gamesQuery.error.message
      : "Couldn't load games."
    : null;

  // Build the platform filter from connected accounts (so a newly added account
  // appears immediately), unioned with any platforms that already have games.
  const accountPlatforms = accountsQuery.data?.map((x) => x.platform) ?? [];
  const hasAnyAccount = accountsQuery.data
    ? accountsQuery.data.length > 0
    : accountsQuery.isError
      ? false
      : null;
  const platforms = Array.from(
    new Set([...(summary?.by_platform.map((p) => p.platform) ?? []), ...accountPlatforms]),
  );
  // Console filter options for PSN (PS5/PS4/PS Vita/PS3), from the user's games.
  const psnConsoles = psnConsolesQuery.data?.consoles ?? [];

  return {
    gamesQuery,
    games,
    total,
    loading,
    initialLoading,
    hasMore,
    gamesError,
    suggestions,
    hasAnyAccount,
    platforms,
    psnConsoles,
  };
}
