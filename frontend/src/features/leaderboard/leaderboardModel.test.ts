import { describe, expect, it } from "vitest";
import type { LeaderboardEntry, SharedGame } from "../../types";
import {
  availablePlatformsFrom,
  filterAndSortSharedGames,
  sortLeaderboardEntries,
} from "./leaderboardModel";

const entry = (over: Partial<LeaderboardEntry> = {}): LeaderboardEntry => ({
  achievements_unlocked: 12,
  achievist_points: 420,
  avatar_url: null,
  display_name: "Alice",
  games_completed: 1,
  games_played: 3,
  milestone_points: 50,
  user_id: 1,
  username: "alice",
  ...over,
});

const player = (over: Partial<SharedGame["players"][number]> = {}) => ({
  avatar_url: null,
  completion_pct: 50,
  display_name: "Alice",
  earned: 5,
  last_played_at: null,
  total: 10,
  user_id: 1,
  username: "alice",
  ...over,
});

const game = (over: Partial<SharedGame> = {}): SharedGame => ({
  icon_url: null,
  last_activity: null,
  name: "Hades",
  platform: "steam",
  platform_game_id: 1,
  players: [player()],
  sgdb_cover_url: null,
  ...over,
});

describe("sortLeaderboardEntries", () => {
  it("returns a descending copy without mutating the input", () => {
    const entries = [
      entry({ user_id: 1, display_name: "Alice", achievist_points: 100 }),
      entry({ user_id: 2, display_name: "Bob", achievist_points: 500 }),
      entry({ user_id: 3, display_name: "Cara", achievist_points: 300 }),
    ];
    const sorted = sortLeaderboardEntries(entries, "achievist_points");

    expect(sorted.map((e) => e.display_name)).toEqual(["Bob", "Cara", "Alice"]);
    expect(entries.map((e) => e.display_name)).toEqual(["Alice", "Bob", "Cara"]);
  });

  it("sorts by the selected metric", () => {
    const entries = [
      entry({ user_id: 1, display_name: "Alice", games_played: 1, milestone_points: 90 }),
      entry({ user_id: 2, display_name: "Bob", games_played: 7, milestone_points: 10 }),
    ];

    expect(sortLeaderboardEntries(entries, "games_played").map((e) => e.display_name)).toEqual([
      "Bob",
      "Alice",
    ]);
    expect(sortLeaderboardEntries(entries, "milestone_points").map((e) => e.display_name)).toEqual([
      "Alice",
      "Bob",
    ]);
  });

  it("returns an empty list when entries are undefined", () => {
    expect(sortLeaderboardEntries(undefined, "achievist_points")).toEqual([]);
  });
});

describe("availablePlatformsFrom", () => {
  it("returns unique platforms sorted alphabetically", () => {
    const games = [
      game({ platform: "xbox" }),
      game({ platform: "steam" }),
      game({ platform: "steam" }),
      game({ platform: "gog" }),
    ];
    expect(availablePlatformsFrom(games)).toEqual(["gog", "steam", "xbox"]);
  });
});

describe("filterAndSortSharedGames", () => {
  const games = [
    game({
      platform_game_id: 1,
      name: "Zelda",
      platform: "steam",
      players: [player({ completion_pct: 80 }), player({ user_id: 2, completion_pct: 50 })],
    }),
    game({
      platform_game_id: 2,
      name: "Alpha",
      platform: "xbox",
      players: [player({ completion_pct: 10 }), player({ user_id: 2, completion_pct: 5 })],
      last_activity: "2026-12-01T00:00:00Z",
    }),
    game({
      platform_game_id: 3,
      name: "Beta",
      platform: "steam",
      players: [player({ completion_pct: 60 })],
      last_activity: "2026-12-02T00:00:00Z",
    }),
    game({
      platform_game_id: 4,
      name: "Gamma",
      platform: "steam",
      players: [player({ completion_pct: 40 }), player({ user_id: 2, completion_pct: 40 })],
      last_activity: null,
    }),
  ];

  it("treats a single-player game's gap as 0 and sorts by ascending gap", () => {
    const sorted = filterAndSortSharedGames(games, "", "", "gap");
    expect(sorted.map((g) => g.name)).toEqual(["Beta", "Gamma", "Alpha", "Zelda"]);
  });

  it("sorts by name with localeCompare", () => {
    const sorted = filterAndSortSharedGames(games, "", "", "name");
    expect(sorted.map((g) => g.name)).toEqual(["Alpha", "Beta", "Gamma", "Zelda"]);
  });

  it("sorts by most recent activity, putting null activity last", () => {
    const sorted = filterAndSortSharedGames(games, "", "", "recent");
    expect(sorted.map((g) => g.name)).toEqual(["Beta", "Alpha", "Zelda", "Gamma"]);
  });

  it("filters by platform and by a trimmed, case-insensitive name search", () => {
    expect(filterAndSortSharedGames(games, "steam", "", "name").map((g) => g.name)).toEqual([
      "Beta",
      "Gamma",
      "Zelda",
    ]);
    expect(filterAndSortSharedGames(games, "", "  ZEL  ", "gap").map((g) => g.name)).toEqual(["Zelda"]);
    expect(filterAndSortSharedGames(games, "xbox", "zel", "gap")).toEqual([]);
  });

  it("returns a new array even when nothing is filtered out", () => {
    const sorted = filterAndSortSharedGames(games, "", "", "gap");
    expect(sorted).not.toBe(games);
  });
});
