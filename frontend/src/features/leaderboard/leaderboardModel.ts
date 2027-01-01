import type { LeaderboardEntry, SharedGame } from "../../types";

export type LeaderboardSort =
  | "achievist_points"
  | "milestone_points"
  | "achievements_unlocked"
  | "games_completed"
  | "games_played";
export type LeaderboardWindow = "all" | "week" | "month";
export type SharedGamesSort = "gap" | "name" | "recent";

export const SORT_LABEL: Record<LeaderboardSort, string> = {
  achievist_points: "Achievist Points",
  milestone_points: "Milestone Points",
  achievements_unlocked: "Achievements unlocked",
  games_completed: "Games completed",
  games_played: "Games played",
};

export const WINDOW_LABEL: Record<LeaderboardWindow, string> = {
  all: "All time",
  week: "This week",
  month: "This month",
};

export const SHARED_SORT_LABEL: Record<SharedGamesSort, string> = {
  gap: "Closest race",
  name: "Alphabetical",
  recent: "Recently played",
};

export const RANK_STYLE = [
  "border-amber-400/40 bg-amber-400/10 text-amber-300",
  "border-slate-300/30 bg-slate-300/10 text-slate-200",
  "border-orange-400/30 bg-orange-400/10 text-orange-300",
];

export const selectClass = "rounded-lg border border-line bg-ink-800 px-2 py-1 text-xs text-slate-200";

/** Descending copy of the entries keyed by the active leaderboard metric. */
export function sortLeaderboardEntries(
  entries: LeaderboardEntry[] | undefined,
  sort: LeaderboardSort,
): LeaderboardEntry[] {
  if (!entries) return [];
  return [...entries].sort((a, b) => b[sort] - a[sort]);
}

/** Distinct platforms present in the shared games, sorted alphabetically. */
export function availablePlatformsFrom(games: SharedGame[]): string[] {
  return Array.from(new Set(games.map((g) => g.platform))).sort();
}

function sharedGap(g: SharedGame): number {
  const sorted = [...g.players].sort((a, b) => b.completion_pct - a.completion_pct);
  return sorted.length >= 2 ? sorted[0].completion_pct - sorted[1].completion_pct : 0;
}

/** Platform/name filters plus the selected shared-games ordering. */
export function filterAndSortSharedGames(
  games: SharedGame[],
  platform: string,
  search: string,
  sort: SharedGamesSort,
): SharedGame[] {
  let filtered = games;
  if (platform) filtered = filtered.filter((g) => g.platform === platform);
  if (search.trim()) {
    const q = search.trim().toLowerCase();
    filtered = filtered.filter((g) => g.name.toLowerCase().includes(q));
  }
  const sorted = [...filtered];
  if (sort === "gap") sorted.sort((a, b) => sharedGap(a) - sharedGap(b));
  else if (sort === "name") sorted.sort((a, b) => a.name.localeCompare(b.name));
  else if (sort === "recent") {
    sorted.sort((a, b) => {
      const at = a.last_activity ? new Date(a.last_activity).getTime() : 0;
      const bt = b.last_activity ? new Date(b.last_activity).getTime() : 0;
      return bt - at;
    });
  }
  return sorted;
}
