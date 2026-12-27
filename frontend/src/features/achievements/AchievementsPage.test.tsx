import { act, render, screen, waitFor } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AchievementSearchResult } from "../../types";

vi.mock("../../api", () => ({
  // The page checks `instanceof ApiError` to decide whether to show the
  // server's message, so the mock must export the same class the page imports.
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    searchAchievements: vi.fn(),
  },
}));

// imported after the mock so AchievementsPage picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { AchievementsPage } = await import("./AchievementsPage");

const ACH: AchievementSearchResult = {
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
};

function setup() {
  return render(
    <MemoryRouter>
      <AchievementsPage />
    </MemoryRouter>,
    { wrapper: createQueryWrapper() },
  );
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllGlobals());

describe("AchievementsPage", () => {
  it("renders each achievement row as a real link to its game", async () => {
    // unlocked, so no GuideLink chip — the row link is the only link on the page
    vi.mocked(api.searchAchievements).mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 30,
      achievements: [ACH],
    });
    setup();

    const row = await screen.findByRole("link", { name: /hollow victory/i });
    expect(row.tagName).toBe("A");
    expect(row.getAttribute("href")).toBe("/games/9");
  });

  it("keeps the guide chip outside the row link on locked achievements", async () => {
    // locked, so the GuideLink chip renders too — it must be a sibling of
    // the row link, never nested inside it (<a> cannot descend from <a>)
    vi.mocked(api.searchAchievements).mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 30,
      achievements: [{ ...ACH, unlocked: false, unlocked_at: null }],
    });
    setup();

    // the row's accessible name carries the description; the guide's doesn't
    const row = await screen.findByRole("link", { name: /win once/i });
    expect(row.getAttribute("href")).toBe("/games/9");
    const guide = screen.getByRole("link", { name: /guide for hollow victory/i });
    expect(row.contains(guide)).toBe(false);
    expect(row.closest("li")!.contains(guide)).toBe(true);
    expect(guide.getAttribute("target")).toBe("_blank");
  });

  it("shows an error with a retry button when the search request fails", async () => {
    vi.mocked(api.searchAchievements).mockRejectedValue(new ApiError(500, "500 Internal Server Error"));

    setup();

    expect(await screen.findByText(/Internal Server Error/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    // the full error must be announced to assistive tech
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText(/No achievements match/)).not.toBeInTheDocument();
  });

  it("renders an achievement duplicated across adjacent pages only once", async () => {
    const callbacks: Array<(entries: IntersectionObserverEntry[]) => void> = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(cb: IntersectionObserverCallback) {
          callbacks.push((entries) => cb(entries, this as unknown as IntersectionObserver));
        }
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    // total > page_size keeps hasNextPage true after page 1 so the sentinel mounts
    vi.mocked(api.searchAchievements)
      .mockResolvedValueOnce({
        total: 32,
        page: 1,
        page_size: 30,
        achievements: [ACH, { ...ACH, platform_ach_id: "def", name: "Second Victory" }],
      })
      .mockResolvedValueOnce({
        total: 32,
        page: 2,
        page_size: 30,
        achievements: [ACH, { ...ACH, platform_ach_id: "ghi", name: "Third Victory" }],
      });

    setup();

    expect(await screen.findByText("Hollow Victory")).toBeInTheDocument();
    await waitFor(() => expect(callbacks).toHaveLength(1));

    await act(async () => {
      callbacks[0]([{ isIntersecting: true } as IntersectionObserverEntry]);
    });

    expect(await screen.findByText("Third Victory")).toBeInTheDocument();
    expect(api.searchAchievements).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));
    // the duplicate appears on both adjacent pages but must render as one row
    expect(screen.getAllByText("Hollow Victory")).toHaveLength(1);
    expect(screen.getByText("Second Victory")).toBeInTheDocument();
  });

  it("keeps the cached results on screen when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    vi.mocked(api.searchAchievements).mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 30,
      achievements: [ACH],
    });
    render(
      <MemoryRouter>
        <AchievementsPage />
      </MemoryRouter>,
      { wrapper: createQueryWrapper(client) },
    );
    expect(await screen.findByRole("link", { name: /hollow victory/i })).toBeInTheDocument();

    vi.mocked(api.searchAchievements).mockRejectedValueOnce(new ApiError(500, "search down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["achievements"] });
    });

    expect(screen.getByRole("link", { name: /hollow victory/i })).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("search down")).not.toBeInTheDocument();
  });
});
