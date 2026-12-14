import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { MilestoneEntry, MilestonesResponse, MilestoneTrack } from "../../types";

vi.mock("../../api", () => ({
  api: {
    accounts: vi.fn(),
    milestones: vi.fn(),
    games: vi.fn(),
    chaseList: vi.fn(),
    // The widget grid's own data (see HomePage.widgets.test.tsx); these only
    // have to resolve here.
    profile: vi.fn(),
    updateHomeLayout: vi.fn(),
    familyRecent: vi.fn(),
    summary: vi.fn(),
  },
}));

// useHomeLayout reports failed saves through useToast, and these tests render
// HomePage without the app's ToastProvider.
vi.mock("../../lib/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn(), achievement: vi.fn() }),
}));

// imported after the mock so HomePage picks up the stub
const { api } = await import("../../api");
const { HomePage } = await import("./HomePage.tsx");

const entry = (over: Partial<MilestoneEntry>): MilestoneEntry => ({
  threshold: 1,
  tier: "bronze",
  points: 10,
  reached_at: "2025-12-01T00:00:00Z",
  achievement_name: null,
  game_name: "First Game",
  platform: "steam",
  icon_url: null,
  ...over,
});

const track = (over: Partial<MilestoneTrack> = {}): MilestoneTrack => ({
  reached: [],
  next: { threshold: 100, current: 0, remaining: 100, tier: "bronze", points: 100 },
  points_earned: 0,
  ...over,
});

const milestones = (over: Partial<MilestonesResponse> = {}): MilestonesResponse => ({
  achievements: track(),
  mastered: track(),
  ...over,
});

// Three landmarks so the timeline has something to collapse.
const reachedTrack = () =>
  track({
    reached: [
      entry({
        threshold: 25,
        tier: "silver",
        points: 250,
        reached_at: "2026-03-01T00:00:00Z",
        achievement_name: "The Big One",
        game_name: "Latest Game",
      }),
      entry({
        threshold: 10,
        points: 100,
        reached_at: "2026-01-15T00:00:00Z",
        achievement_name: "Midway",
        game_name: "Older Game",
      }),
      entry({ threshold: 1, points: 10, reached_at: "2025-12-01T00:00:00Z" }),
    ],
    next: { threshold: 50, current: 30, remaining: 20, tier: "gold", points: 500 },
    points_earned: 360,
  });

// Prints where the router ended up, so the card's navigation is observable.
function LocationProbe() {
  const loc = useLocation();
  return <div>{`loc:${loc.pathname}${loc.search}`}</div>;
}

function setup() {
  vi.mocked(api.accounts).mockResolvedValue([{ id: 1 }] as never);
  vi.mocked(api.milestones).mockResolvedValue(
    milestones({ achievements: reachedTrack() }) as never,
  );
  vi.mocked(api.games).mockResolvedValue({ games: [] } as never);
  vi.mocked(api.chaseList).mockResolvedValue([] as never);
  vi.mocked(api.profile).mockResolvedValue({ home_layout: null } as never);
  vi.mocked(api.updateHomeLayout).mockResolvedValue({ home_layout: null } as never);
  vi.mocked(api.familyRecent).mockResolvedValue({ events: [], you_share: false } as never);
  vi.mocked(api.summary).mockResolvedValue({ by_platform: [] } as never);
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <LocationProbe />
      <HomePage />
    </MemoryRouter>,
  );
}

beforeEach(() => vi.clearAllMocks());

describe("milestone card", () => {
  it("keeps the older milestones collapsed behind a History toggle", async () => {
    setup();

    expect(await screen.findByText("Achievement milestones")).toBeInTheDocument();
    // the latest landmark is on the card; the older ones are not
    expect(screen.getByText(/The Big One/)).toBeInTheDocument();
    expect(screen.queryByText(/Midway/)).not.toBeInTheDocument();

    const toggle = screen.getByRole("button", { name: /history/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    // every reached entry, newest first, with tier, name, date and points
    expect(screen.getAllByText(/The Big One/)).toHaveLength(2); // card + timeline
    expect(screen.getByText(/Midway · Older Game/)).toBeInTheDocument();
    expect(screen.getByText(/First Game/)).toBeInTheDocument();
    expect(screen.getAllByText("Silver")).toHaveLength(2); // card badge + timeline
    expect(screen.getByText("+250")).toBeInTheDocument();
    expect(screen.getByText("+100")).toBeInTheDocument();

    // expanding the timeline must not be read as clicking the card
    expect(screen.getByText("loc:/")).toBeInTheDocument();

    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/Midway/)).not.toBeInTheDocument();
  });

  it("rings the landmark number with progress toward the next milestone", async () => {
    setup();

    await screen.findByText("Achievement milestones");
    // gradient-stroked arc, and the number it wraps is the reached threshold
    expect(document.querySelector("linearGradient")).not.toBeNull();
    expect(screen.getByText("25")).toBeInTheDocument();
    // the next-milestone row stays, but not a second progress bar
    expect(screen.getByText("50")).toBeInTheDocument();
    expect(screen.getByText("20 to go")).toBeInTheDocument();
  });

  it("opens the Achievements page when the card itself is clicked", async () => {
    setup();

    await screen.findByText("Achievement milestones");
    await userEvent.click(
      screen.getByRole("button", { name: /open achievement milestones in achievements/i }),
    );

    expect(screen.getByText("loc:/achievements")).toBeInTheDocument();
  });
});
