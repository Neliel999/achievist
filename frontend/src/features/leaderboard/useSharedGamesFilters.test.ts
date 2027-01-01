import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SharedGame, SharedGamesResponse } from "../../types";
import { useSharedGamesFilters } from "./useSharedGamesFilters";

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

const shared = (games: SharedGame[]): SharedGamesResponse => ({ games, you_share: true });

// Gap, name and recent orderings disagree for this fixture, so a broken
// comparator cannot pass the assertions below.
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
  }),
];

describe("useSharedGamesFilters", () => {
  it("starts empty until shared games load", () => {
    const { result } = renderHook(() => useSharedGamesFilters(undefined));

    expect(result.current.sgPlatform).toBe("");
    expect(result.current.sgSort).toBe("gap");
    expect(result.current.sgSearch).toBe("");
    expect(result.current.availablePlatforms).toEqual([]);
    expect(result.current.filteredSharedGames).toEqual([]);
  });

  it("derives sorted unique platform options from the shared games", () => {
    const { result } = renderHook(() => useSharedGamesFilters(shared(games)));

    expect(result.current.availablePlatforms).toEqual(["steam", "xbox"]);
    expect(result.current.filteredSharedGames.map((g) => g.name)).toEqual([
      "Beta",
      "Gamma",
      "Alpha",
      "Zelda",
    ]);
  });

  it("applies platform, search and sort changes", () => {
    const { result } = renderHook(() => useSharedGamesFilters(shared(games)));

    act(() => result.current.setSgPlatform("steam"));
    expect(result.current.filteredSharedGames.map((g) => g.name)).toEqual([
      "Beta",
      "Gamma",
      "Zelda",
    ]);

    act(() => result.current.setSgPlatform(""));
    act(() => result.current.setSgSearch("  ALP  "));
    expect(result.current.filteredSharedGames.map((g) => g.name)).toEqual(["Alpha"]);

    act(() => result.current.setSgSearch(""));
    act(() => result.current.setSgSort("recent"));
    expect(result.current.filteredSharedGames.map((g) => g.name)).toEqual([
      "Beta",
      "Alpha",
      "Zelda",
      "Gamma",
    ]);

    act(() => result.current.setSgSort("name"));
    expect(result.current.filteredSharedGames.map((g) => g.name)).toEqual([
      "Alpha",
      "Beta",
      "Gamma",
      "Zelda",
    ]);
  });
});
