import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { PlatformSummary, Summary } from "../types";

vi.mock("../api", () => ({
  api: { profile: vi.fn() },
}));

const { api } = await import("../api");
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
  it("renders the headline stats as tiles, completion with its ring", async () => {
    vi.mocked(api.profile).mockResolvedValue({
      display_name: "Player",
      avatar_url: null,
      background_url: null,
      share_stats: false,
      home_layout: null,
    } as never);

    render(<SummaryBar summary={summary()} />);

    expect(await screen.findByText("Player")).toBeInTheDocument();
    // completion tile: big value + ring centre label
    expect(screen.getAllByText("50%").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/^completion$/i)).toBeInTheDocument();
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
    );

    expect(await screen.findByText("Steam")).toBeInTheDocument();
    expect(screen.getByText("PlayStation")).toBeInTheDocument();
    expect(screen.getByText("+1 more")).toBeInTheDocument(); // 6 platforms, 5 shown
    // chips carry their completion in the tooltip
    expect(screen.getByTitle(/PlayStation — 10 earned, 25% complete/)).toBeInTheDocument();
  });
});
