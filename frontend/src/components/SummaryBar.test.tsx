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
  it("renders the headline stats as tiles, completion without a ring", async () => {
    vi.mocked(api.profile).mockResolvedValue({
      display_name: "Player",
      avatar_url: null,
      background_url: null,
      share_stats: false,
      home_layout: null,
    } as never);

    render(<SummaryBar summary={summary()} />);

    expect(await screen.findByText("Player")).toBeInTheDocument();
    // completion: the percentage is the tile's value and the strip's, and
    // appears nowhere else. The tile used to render it twice (value + ring
    // centre), which is exactly the duplication that squeezed the label at two
    // columns on a phone.
    expect(screen.getAllByText("50%")).toHaveLength(2);
    // both layouts are in the DOM; the breakpoint picks one via CSS (see the
    // strip test below), so each label appears once per layout.
    expect(screen.getAllByText(/^completion$/i)).toHaveLength(2);
    // no ring geometry in the header: ProgressRing is the only thing that
    // emits a gradient def + a url(#…) stroke, and the tile has no ringPct.
    expect(document.querySelector("linearGradient")).toBeNull();
    expect(document.querySelector('circle[stroke^="url(#"]')).toBeNull();
    // the only progressbars are the per-platform chips (one chip here), none
    // from the completion tile or the mobile strip.
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
    // "300" also appears as the Steam chip's earned count
    expect(screen.getAllByText("300").length).toBeGreaterThanOrEqual(1); // achievements
    expect(screen.getByText("42")).toBeInTheDocument(); // games
    expect(screen.getByText("3")).toBeInTheDocument(); // perfect games
    expect(screen.getByText("40h")).toBeInTheDocument(); // 2400 minutes
    expect(screen.getByText(/^playtime$/i)).toBeInTheDocument();
  });

  /**
   * Below sm the banner is a ~56px strip: avatar, name and two inline stats.
   * The full grid and the pill row are hidden with CSS rather than unmounted,
   * so there is one variant in the accessibility tree at a time — jsdom cannot
   * evaluate the media query, so these assertions are about the classes that
   * carry the gate; e2e/test_layout.py checks what actually paints.
   */
  it("condenses to a strip below sm while keeping the full banner in the DOM", async () => {
    vi.mocked(api.profile).mockResolvedValue({
      display_name: "Player",
      avatar_url: null,
      background_url: null,
      share_stats: false,
      home_layout: null,
    } as never);

    render(<SummaryBar summary={summary()} />);

    expect(await screen.findByText("Player")).toBeInTheDocument();

    const strip = screen.getByTestId("summary-strip-stats");
    expect(strip.className).toContain("sm:hidden");
    // the strip carries the two headline numbers, and it is a sibling of the
    // name row (so the avatar/name/edit-profile behaviour is shared by both
    // layouts instead of duplicated)
    expect(strip.textContent).toContain("50%");
    expect(strip.textContent).toContain("300");
    expect(strip.textContent).toContain("Completion");
    expect(strip.textContent).toContain("Achievements");

    // five tiles, still rendered, now desktop-only
    const grid = screen.getByText(/^playtime$/i).closest("div[class*='hidden']");
    expect(grid?.className).toContain("hidden");
    expect(grid?.className).toContain("sm:grid");
    expect(grid?.className).toContain("xl:grid-cols-5");
    for (const label of ["completion", "achievements", "games", "perfect games", "playtime"]) {
      expect(screen.getAllByText(new RegExp(`^${label}$`, "i")).length).toBeGreaterThanOrEqual(1);
    }

    // the platform pills go with it
    expect(screen.getByText("Steam").closest("div[class*='hidden']")?.className).toContain("sm:flex");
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
