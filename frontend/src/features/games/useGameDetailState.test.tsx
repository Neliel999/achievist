import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Achievement } from "../../types";
import { useGameDetailState } from "./useGameDetailState";

const ach = (over: Partial<Achievement> = {}): Achievement => ({
  platform_ach_id: "a1",
  name: "First Steps",
  description: null,
  icon_url: null,
  points: 10,
  rarity_pct: 41,
  guide_url: null,
  unlocked: true,
  unlocked_at: "2026-01-01T00:00:00Z",
  ...over,
});

const names = (list: Achievement[]) => list.map((a) => a.name ?? a.platform_ach_id);

describe("useGameDetailState", () => {
  it("starts unfiltered and preserves the incoming order by default", () => {
    const list = [ach({ platform_ach_id: "b", name: "Beta" }), ach({ platform_ach_id: "a", name: "Alpha" })];
    const { result } = renderHook(({ achs }) => useGameDetailState(7, achs), {
      initialProps: { achs: list },
    });

    expect(result.current.search).toBe("");
    expect(result.current.status).toBe("all");
    expect(result.current.sort).toBe("default");
    expect(names(result.current.visibleAchs)).toEqual(["Beta", "Alpha"]);
  });

  it("filters by status and by trimmed case-insensitive name/description search", () => {
    const unlocked = ach({ platform_ach_id: "a1", name: "Alpha", unlocked: true });
    const described = ach({
      platform_ach_id: "a2",
      name: "Beta",
      description: "Collect all the things",
      unlocked: true,
    });
    const locked = ach({ platform_ach_id: "a3", name: "Gamma", description: "Secret ending", unlocked: false });
    const { result } = renderHook(() => useGameDetailState(7, [unlocked, described, locked]));

    act(() => result.current.setStatus("unlocked"));
    expect(names(result.current.visibleAchs)).toEqual(["Alpha", "Beta"]);

    act(() => result.current.setStatus("locked"));
    expect(names(result.current.visibleAchs)).toEqual(["Gamma"]);

    act(() => {
      result.current.setStatus("all");
      result.current.setSearch("  COLLECT ");
    });
    expect(names(result.current.visibleAchs)).toEqual(["Beta"]);

    act(() => result.current.setSearch("SECRET"));
    expect(names(result.current.visibleAchs)).toEqual(["Gamma"]);
  });

  it("sorts by name, rarity, points and unlock date without mutating the input", () => {
    const input = [
      ach({ platform_ach_id: "b", name: "Beta", rarity_pct: 30, points: 50, unlocked_at: "2026-01-02T00:00:00Z" }),
      ach({ platform_ach_id: "a", name: "Alpha", rarity_pct: null, points: null, unlocked_at: null }),
      ach({ platform_ach_id: "c", name: null, rarity_pct: 2, points: 100, unlocked_at: "2026-01-03T00:00:00Z" }),
    ];
    const { result } = renderHook(() => useGameDetailState(7, input));

    act(() => result.current.setSort("name"));
    expect(names(result.current.visibleAchs)).toEqual(["Alpha", "Beta", "c"]);

    act(() => result.current.setSort("rarity"));
    expect(names(result.current.visibleAchs)).toEqual(["c", "Beta", "Alpha"]);

    act(() => result.current.setSort("points"));
    expect(names(result.current.visibleAchs)).toEqual(["c", "Beta", "Alpha"]);

    act(() => result.current.setSort("unlocked_at"));
    expect(names(result.current.visibleAchs)).toEqual(["c", "Beta", "Alpha"]);

    expect(input.map((a) => a.name ?? a.platform_ach_id)).toEqual(["Beta", "Alpha", "c"]);
  });

  it("resets search, status and sort when the game id changes", () => {
    const list = [ach({ platform_ach_id: "a1", name: "Alpha" }), ach({ platform_ach_id: "a2", name: "Beta" })];
    const { result, rerender } = renderHook(
      ({ gameId, achs }: { gameId: number; achs: Achievement[] }) => useGameDetailState(gameId, achs),
      { initialProps: { gameId: 7, achs: list } },
    );

    act(() => {
      result.current.setSearch("alp");
      result.current.setStatus("locked");
      result.current.setSort("points");
    });
    expect(result.current.search).toBe("alp");

    rerender({ gameId: 8, achs: list });

    expect(result.current.search).toBe("");
    expect(result.current.status).toBe("all");
    expect(result.current.sort).toBe("default");
    expect(names(result.current.visibleAchs)).toEqual(["Alpha", "Beta"]);
  });

  it("returns no rows until achievement data arrives", () => {
    const list = [ach({ platform_ach_id: "a1", name: "Alpha" })];
    const { result, rerender } = renderHook(
      ({ achs }: { achs: Achievement[] | undefined }) => useGameDetailState(7, achs),
      { initialProps: { achs: undefined } as { achs: Achievement[] | undefined } },
    );

    expect(result.current.visibleAchs).toEqual([]);
    rerender({ achs: list });
    expect(names(result.current.visibleAchs)).toEqual(["Alpha"]);
  });
});
