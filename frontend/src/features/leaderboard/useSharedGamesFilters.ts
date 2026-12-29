import { useMemo, useState } from "react";
import type { SharedGamesResponse } from "../../types";
import type { SharedGamesSort } from "./leaderboardModel";
import { availablePlatformsFrom, filterAndSortSharedGames } from "./leaderboardModel";

export function useSharedGamesFilters(gamesData: SharedGamesResponse | undefined) {
  const [sgPlatform, setSgPlatform] = useState("");
  const [sgSort, setSgSort] = useState<SharedGamesSort>("gap");
  const [sgSearch, setSgSearch] = useState("");

  const availablePlatforms = useMemo(
    () => availablePlatformsFrom(gamesData?.games ?? []),
    [gamesData],
  );

  const filteredSharedGames = useMemo(() => {
    if (!gamesData) return [];
    return filterAndSortSharedGames(gamesData.games, sgPlatform, sgSearch, sgSort);
  }, [gamesData, sgPlatform, sgSearch, sgSort]);

  return {
    sgPlatform,
    setSgPlatform,
    sgSort,
    setSgSort,
    sgSearch,
    setSgSearch,
    availablePlatforms,
    filteredSharedGames,
  };
}
