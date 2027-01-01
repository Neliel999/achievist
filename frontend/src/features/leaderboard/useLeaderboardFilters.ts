import { useMemo, useState } from "react";
import type { LeaderboardResponse } from "../../types";
import type { LeaderboardSort, LeaderboardWindow } from "./leaderboardModel";
import { sortLeaderboardEntries } from "./leaderboardModel";

export function useLeaderboardFilters() {
  const [lbPlatform, setLbPlatform] = useState("");
  const [lbWindow, setLbWindow] = useState<LeaderboardWindow>("all");
  const [lbSort, setLbSort] = useState<LeaderboardSort>("achievist_points");

  const lbParams = useMemo(
    () => ({ platform: lbPlatform || undefined, window: lbWindow === "all" ? undefined : lbWindow }),
    [lbPlatform, lbWindow],
  );

  return { lbPlatform, setLbPlatform, lbWindow, setLbWindow, lbSort, setLbSort, lbParams };
}

// Sorts the server-returned entries only: platform filtering is server-side
// via lbParams, so this deliberately does NOT client-filter by lbPlatform —
// do not thread the platform in here.
export function useSortedLeaderboardEntries(
  data: LeaderboardResponse | undefined,
  lbSort: LeaderboardSort,
) {
  return useMemo(() => {
    if (!data) return [];
    return sortLeaderboardEntries(data.entries, lbSort);
  }, [data, lbSort]);
}
