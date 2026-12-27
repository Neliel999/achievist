import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { Stats } from "../../types";

// recharts' ResponsiveContainer constructs a ResizeObserver on mount and jsdom
// has none. A no-op stub is enough: the charts render at 0 size here, which is
// fine — these tests assert on the surrounding page, not on the SVG.
beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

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
    statistics: vi.fn(),
  },
}));

// imported after the mock so StatisticsPage picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { StatisticsPage } = await import("./StatisticsPage.tsx");

// A complete-but-empty payload: every array is present so the page can render
// its empty states, and the general counters cover the headline tiles.
const stats: Stats = {
  general: {
    unlocked: 5,
    locked: 3,
    games_total: 2,
    mastered: 1,
    finished: 1,
    avg_completion: 50,
    absolute_completion: 40,
    active_games: 1,
    untouched_games: 1,
    daily_max: 2,
    best_month_cnt: 4,
    best_day: null,
    best_month: null,
    best_streak_days: 3,
    best_streak_start: null,
    best_streak_end: null,
    monthly_max: 6,
  },
  rarity: [],
  completion_dist: [],
  platforms: [],
  progression: [],
  points_progression: [],
  progression_years: [],
  on_this_day: [],
};

function setup() {
  return render(
    <MemoryRouter>
      <StatisticsPage />
    </MemoryRouter>,
    { wrapper: createQueryWrapper() },
  );
}

beforeEach(() => vi.clearAllMocks());

describe("StatisticsPage load states", () => {
  it("shows an error with a retry button instead of loading forever when the request fails", async () => {
    // api.get throws an ApiError on a non-2xx response, carrying the server detail
    vi.mocked(api.statistics).mockRejectedValue(new ApiError(500, "500 Internal Server Error"));

    setup();

    expect(await screen.findByText(/Internal Server Error/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.queryByText(/Loading statistics/)).not.toBeInTheDocument();
  });

  it("renders the headline tiles when the request succeeds", async () => {
    vi.mocked(api.statistics).mockResolvedValue(stats);

    setup();

    expect(await screen.findByText("Unlocked")).toBeInTheDocument();
    expect(screen.getByText("5")).toBeInTheDocument();
    expect(screen.queryByText(/Loading statistics/)).not.toBeInTheDocument();
    // the empty rarities still get their own empty state rather than a blank card
    expect(screen.getByText(/No rarity data yet/)).toBeInTheDocument();
  });

  it("recovers when Retry is clicked after a failed first load", async () => {
    vi.mocked(api.statistics).mockRejectedValueOnce(new ApiError(502, "502 Bad Gateway")).mockResolvedValue(stats);

    setup();

    const retry = await screen.findByRole("button", { name: "Retry" });
    expect(api.statistics).toHaveBeenCalledTimes(1);

    fireEvent.click(retry);

    await waitFor(() => expect(screen.getByText("Unlocked")).toBeInTheDocument());
    expect(api.statistics).toHaveBeenCalledTimes(2);
    expect(screen.getByText("Backlog")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("falls back to the generic error message when the failure is not an ApiError", async () => {
    vi.mocked(api.statistics).mockRejectedValue(new Error("socket hang up"));

    setup();

    expect(await screen.findByText("Could not load statistics", { selector: "p" })).toBeInTheDocument();
    expect(screen.queryByText("socket hang up")).not.toBeInTheDocument();
  });

  it("keeps the cached statistics on screen when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    vi.mocked(api.statistics).mockResolvedValue(stats);
    render(
      <MemoryRouter>
        <StatisticsPage />
      </MemoryRouter>,
      { wrapper: createQueryWrapper(client) },
    );
    expect(await screen.findByText("Unlocked")).toBeInTheDocument();

    vi.mocked(api.statistics).mockRejectedValueOnce(new ApiError(500, "stats down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["statistics"] });
    });

    expect(screen.getByText("Unlocked")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("stats down")).not.toBeInTheDocument();
  });
});
