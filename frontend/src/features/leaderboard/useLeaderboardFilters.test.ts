import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { LeaderboardEntry, LeaderboardResponse } from "../../types";
import { useLeaderboardFilters, useSortedLeaderboardEntries } from "./useLeaderboardFilters";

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

const board = (entries: LeaderboardEntry[]): LeaderboardResponse => ({ entries, you_share: true });

describe("useLeaderboardFilters", () => {
  it("starts with all-time, no platform filter and achievist points", () => {
    const { result } = renderHook(() => useLeaderboardFilters());

    expect(result.current.lbPlatform).toBe("");
    expect(result.current.lbWindow).toBe("all");
    expect(result.current.lbSort).toBe("achievist_points");
    expect(result.current.lbParams).toEqual({ platform: undefined, window: undefined });
  });

  it("maps platform and window into the query params, omitting defaults", () => {
    const { result } = renderHook(() => useLeaderboardFilters());

    act(() => result.current.setLbPlatform("steam"));
    act(() => result.current.setLbWindow("week"));
    expect(result.current.lbParams).toEqual({ platform: "steam", window: "week" });

    act(() => result.current.setLbWindow("all"));
    act(() => result.current.setLbPlatform(""));
    expect(result.current.lbParams).toEqual({ platform: undefined, window: undefined });
  });
});

describe("useSortedLeaderboardEntries", () => {
  it("returns an empty list until leaderboard data arrives", () => {
    const { result } = renderHook(() => useSortedLeaderboardEntries(undefined, "achievist_points"));

    expect(result.current).toEqual([]);
  });

  it("re-sorts when the selected sort changes without mutating the response", () => {
    const entries = [
      entry({ user_id: 1, display_name: "Alice", achievist_points: 100, games_played: 5 }),
      entry({ user_id: 2, display_name: "Bob", achievist_points: 500, games_played: 1 }),
    ];
    const { result } = renderHook(
      () => {
        const filters = useLeaderboardFilters();
        const sortedEntries = useSortedLeaderboardEntries(board(entries), filters.lbSort);
        return { ...filters, sortedEntries };
      },
    );

    expect(result.current.sortedEntries.map((e) => e.display_name)).toEqual(["Bob", "Alice"]);

    act(() => result.current.setLbSort("games_played"));
    expect(result.current.sortedEntries.map((e) => e.display_name)).toEqual(["Alice", "Bob"]);
    expect(entries.map((e) => e.display_name)).toEqual(["Alice", "Bob"]);
  });
});
