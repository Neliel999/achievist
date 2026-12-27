import { act, render, screen } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { PlatformSummary, Summary } from "../types";

vi.mock("../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: { profile: vi.fn() },
}));

const { api, ApiError } = await import("../api");
const { appQueryDefaults, createQueryWrapper } = await import("../lib/queryClient");
const { SummaryBar } = await import("./SummaryBar");

const platform = (over: Partial<PlatformSummary> = {}): PlatformSummary => ({
  platform: "steam",
  games: 42,
  earned: 300,
  possible: 600,
  pct: 50,
  total_playtime_minutes: 2400,
  last_sync: null,
  most_played: true,
  ...over,
});

const summary = (over: Partial<Summary> = {}): Summary => ({
  total_games: 42,
  total_earned: 300,
  total_possible: 600,
  overall_pct: 50,
  perfect_games: 3,
  by_platform: [platform()],
  ...over,
});

describe("SummaryBar", () => {
  it("renders the headline stats as tiles, completion without a ring", async () => {
    vi.mocked(api.profile).mockResolvedValue({
      display_name: "Player",
      avatar_url: null,
      background_url: null,
      share_stats: false,
      home_layout: null,
    } as never);

    render(<SummaryBar summary={summary()} />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("Player")).toBeInTheDocument();
    // completion tile: the percentage is the tile's value and appears once.
    // It used to render twice (value + ring centre), which is exactly the
    // duplication that squeezed the label at two columns on a phone.
    expect(screen.getAllByText("50%")).toHaveLength(1);
    expect(screen.getByText(/^completion$/i)).toBeInTheDocument();
    // no ring geometry in the header: ProgressRing is the only thing that
    // emits a gradient def + a url(#…) stroke, and the tile has no ringPct.
    expect(document.querySelector("linearGradient")).toBeNull();
    expect(document.querySelector('circle[stroke^="url(#"]')).toBeNull();
    // the only progressbars are the per-platform chips (one chip here), none
    // from the completion tile.
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
    // "300" also appears as the Steam chip's earned count
    expect(screen.getAllByText("300").length).toBeGreaterThanOrEqual(1); // achievements
    expect(screen.getByText("42")).toBeInTheDocument(); // games
    expect(screen.getByText("3")).toBeInTheDocument(); // perfect games
    expect(screen.getByText("40h")).toBeInTheDocument(); // 2400 minutes
    expect(screen.getByText(/^playtime$/i)).toBeInTheDocument();
  });

  it("shows one chip per platform with earned count, and overflows the rest", async () => {
    vi.mocked(api.profile).mockResolvedValue({
      display_name: null,
      avatar_url: null,
      background_url: null,
      share_stats: false,
      home_layout: null,
    } as never);

    render(
      <SummaryBar
        summary={summary({
          by_platform: [
            platform(),
            platform({ platform: "psn", games: 7, earned: 10, possible: 20, pct: 25 }),
            platform({ platform: "xbox", games: 1, earned: 0, possible: 5, pct: 0 }),
            platform({ platform: "gog", games: 2, earned: 4, possible: 10, pct: 40 }),
            platform({ platform: "ea", games: 1, earned: 1, possible: 2, pct: 50 }),
            platform({ platform: "ubisoft", games: 1, earned: 0, possible: 1, pct: 0 }),
          ],
        })}
      />,
      { wrapper: createQueryWrapper() },
    );

    expect(await screen.findByText("Steam")).toBeInTheDocument();
    expect(screen.getByText("PlayStation")).toBeInTheDocument();
    expect(screen.getByText("+1 more")).toBeInTheDocument(); // 6 platforms, 5 shown
    // chips carry their completion in the tooltip
    expect(screen.getByTitle(/PlayStation — 10 earned, 25% complete/)).toBeInTheDocument();
  });

  it("shows an explicit profile error while the summary tiles still render", async () => {
    vi.mocked(api.profile).mockRejectedValue(new ApiError(500, "Profile unavailable"));

    render(<SummaryBar summary={summary()} />, { wrapper: createQueryWrapper() });

    expect(await screen.findByRole("alert")).toHaveTextContent("Profile unavailable");
    expect(screen.getByText("50%")).toBeInTheDocument();
  });

  it("keeps the cached profile and warns when a refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    vi.mocked(api.profile).mockResolvedValue({
      display_name: "Player",
      avatar_url: null,
      background_url: null,
      share_stats: false,
      home_layout: null,
    } as never);
    render(<SummaryBar summary={summary()} />, { wrapper: createQueryWrapper(client) });
    expect(await screen.findByText("Player")).toBeInTheDocument();

    vi.mocked(api.profile).mockRejectedValue(new ApiError(500, "Profile unavailable"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["profile"] });
    });

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Couldn't refresh — showing cached data.",
    );
    expect(screen.getByText("Player")).toBeInTheDocument();
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
