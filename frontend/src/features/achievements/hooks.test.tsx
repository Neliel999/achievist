import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AchievementSearchResponse, AchievementSearchResult } from "../../types";

vi.mock("../../api", () => ({
  api: {
    searchAchievements: vi.fn(),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useAchievementSearch } = await import("./hooks");

const ach = (over: Partial<AchievementSearchResult> = {}): AchievementSearchResult => ({
  platform_game_id: 9,
  platform_ach_id: "abc",
  platform: "xbox",
  name: "Hollow Victory",
  description: "Win once",
  game_name: "Some Other Game",
  icon_url: null,
  sgdb_cover_url: null,
  game_icon_url: null,
  points: 10,
  rarity_pct: 1.2,
  unlocked: true,
  unlocked_at: "2026-01-02T03:04:05Z",
  ...over,
});

const page = (
  n: number,
  total: number,
  achievements: AchievementSearchResult[],
  pageSize: number,
): AchievementSearchResponse => ({ achievements, page: n, page_size: pageSize, total });

const names = (data: { pages: AchievementSearchResponse[] } | undefined) =>
  data?.pages[0]?.achievements.map((a) => a.name);

beforeEach(() => {
  vi.mocked(api.searchAchievements).mockReset();
});

describe("useAchievementSearch infinite-query contract", () => {
  it("advances the cursor by one page and reports no next page on the last one", async () => {
    vi.mocked(api.searchAchievements).mockImplementation(async (q) => {
      const n = q.page ?? 1;
      return page(n, 5, [ach({ platform_ach_id: `a${n}`, name: `Row ${n}` })], 2);
    });

    const { result, unmount } = renderHook(
      () => useAchievementSearch({ sort: "rarity", page_size: 2 }),
      { wrapper: createQueryWrapper() },
    );

    await waitFor(() => expect(result.current.data?.pages).toHaveLength(1));
    expect(result.current.hasNextPage).toBe(true);
    expect(api.searchAchievements).toHaveBeenLastCalledWith({ sort: "rarity", page_size: 2, page: 1 });

    await act(async () => {
      await result.current.fetchNextPage();
    });
    await waitFor(() => expect(result.current.data?.pages).toHaveLength(2));
    expect(api.searchAchievements).toHaveBeenLastCalledWith({ sort: "rarity", page_size: 2, page: 2 });
    expect(result.current.hasNextPage).toBe(true);

    await act(async () => {
      await result.current.fetchNextPage();
    });
    await waitFor(() => expect(result.current.data?.pages).toHaveLength(3));
    expect(api.searchAchievements).toHaveBeenLastCalledWith({ sort: "rarity", page_size: 2, page: 3 });
    // page 3 * page_size 2 = 6 >= total 5 -> getNextPageParam returns undefined
    expect(result.current.hasNextPage).toBe(false);
    unmount();
  });

  it("stops the cursor when the last page exactly fills the total", async () => {
    vi.mocked(api.searchAchievements).mockResolvedValue(
      page(1, 2, [ach({ platform_ach_id: "a" }), ach({ platform_ach_id: "b" })], 2),
    );

    const { result, unmount } = renderHook(
      () => useAchievementSearch({ sort: "name", page_size: 2 }),
      { wrapper: createQueryWrapper() },
    );

    await waitFor(() => expect(result.current.data?.pages).toHaveLength(1));
    expect(result.current.hasNextPage).toBe(false);
    expect(api.searchAchievements).toHaveBeenCalledTimes(1);

    await act(async () => {
      await result.current.fetchNextPage();
    });
    expect(api.searchAchievements).toHaveBeenCalledTimes(1);
    unmount();
  });

  it("keeps the previous filter's rows while the new filter's first page is pending", async () => {
    let releaseNext!: (value: AchievementSearchResponse) => void;
    const nextPage = new Promise<AchievementSearchResponse>((resolve) => {
      releaseNext = resolve;
    });
    vi.mocked(api.searchAchievements).mockImplementation((q) =>
      q.q === "new-filter"
        ? nextPage
        : Promise.resolve(
            page(1, 1, [ach({ platform_ach_id: "old", name: "Old Filter Row" })], 30),
          ),
    );

    const { result, rerender, unmount } = renderHook(
      ({ q }: { q: string }) => useAchievementSearch({ q, sort: "rarity", page_size: 30 }),
      { initialProps: { q: "old-filter" }, wrapper: createQueryWrapper() },
    );

    await waitFor(() => expect(names(result.current.data)).toEqual(["Old Filter Row"]));

    rerender({ q: "new-filter" });

    await waitFor(() => expect(result.current.isPlaceholderData).toBe(true));
    expect(result.current.isFetching).toBe(true);
    expect(names(result.current.data)).toEqual(["Old Filter Row"]);

    await act(async () => {
      releaseNext(page(1, 1, [ach({ platform_ach_id: "new", name: "New Filter Row" })], 30));
    });
    await waitFor(() => expect(names(result.current.data)).toEqual(["New Filter Row"]));
    expect(result.current.isPlaceholderData).toBe(false);
    unmount();
  });
});
