import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Game, MilestonesResponse, PlatformSummary } from "../../../types";
import { LastPlayedWidget } from "./LastPlayedWidget";
import type { WidgetContext } from "./types";

const game = (id: number, name: string): Game => ({
  platform_game_id: id,
  platform: "steam",
  platform_app_id: `app-${id}`,
  name,
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  guide_url: null,
  igdb_cover_url: null,
  playtime_minutes: 60,
  earned_achievements: 10,
  total_achievements: 50,
  completion_pct: 20,
  last_played_at: "2026-03-01T20:00:00Z",
  hltb_remaining: null,
  canonical_game_id: null,
  canonical_name: null,
  deck: null,
});

const ctx = (recentGames: Game[], navigate: (path: string) => void = vi.fn()): WidgetContext => ({
  milestones: null as MilestonesResponse | null,
  quickWins: [],
  chaseList: [],
  lastPlayed: recentGames[0] ?? null,
  recentGames,
  recentUnlocks: [],
  byPlatform: [] as PlatformSummary[],
  navigate,
});

const threeGames = [game(1, "Game One"), game(2, "Game Two"), game(3, "Game Three")];

function setup({
  recent = threeGames,
  count = 5,
  autoplaySec = 0,
  wide = false,
  navigate = vi.fn(),
}: {
  recent?: Game[];
  count?: number;
  autoplaySec?: number;
  wide?: boolean;
  navigate?: (path: string) => void;
} = {}) {
  render(
    <LastPlayedWidget {...ctx(recent, navigate)} count={count} autoplaySec={autoplaySec} wide={wide} />,
  );
  return navigate;
}

const region = () => screen.getByRole("region", { name: /recently played games/i });
const track = () => screen.getByTestId("lp-track") as HTMLElement;
const activeName = () =>
  (region().querySelector('[data-active="true"]') as HTMLElement).textContent ?? "";
const pointer = (type: string, x: number) =>
  new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: 0 });

beforeEach(() => {
  vi.useRealTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("navigation", () => {
  it("pages through with the arrow buttons and disables them at the ends", () => {
    setup();
    expect(activeName()).toContain("Game One");
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous game" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeName()).toContain("Game Two");
    expect(screen.getByText("2 / 3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeName()).toContain("Game Three");
    expect(screen.getByRole("button", { name: "Next game" })).toBeDisabled();
  });

  it("caps the carousel at the count setting", () => {
    setup({ count: 2 });
    expect(screen.getByText("1 / 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeName()).toContain("Game Two");
    expect(screen.getByRole("button", { name: "Next game" })).toBeDisabled();
  });

  it("opens the game on a plain click", () => {
    const navigate = setup();
    fireEvent.click(screen.getByRole("button", { name: /open game one/i }));
    expect(navigate).toHaveBeenCalledWith("/games/1");
  });

  it("renders nothing when no game has a play date", () => {
    const { container } = render(
      <LastPlayedWidget {...ctx([])} count={5} autoplaySec={0} wide={false} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("gradual swipe", () => {
  it("tracks the pointer live, then snaps to the next slide on release", () => {
    setup();
    fireEvent(region(), pointer("pointerdown", 300));
    fireEvent(region(), pointer("pointermove", 200));
    // following the pointer: 100px left, no transition
    expect(track().style.transform).toBe("translateX(calc(0% + -100px))");
    expect(track().style.transition).toBe("none");
    expect(activeName()).toContain("Game One");

    fireEvent(region(), pointer("pointerup", 100));
    // released past the threshold: snapped to slide 2 with an animated transition
    expect(activeName()).toContain("Game Two");
    expect(track().style.transform).toBe("translateX(calc(-100% + 0px))");
    expect(track().style.transition).toContain("transform");
  });

  it("swipes back to the previous slide on a rightward drag", () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeName()).toContain("Game Two");

    fireEvent(region(), pointer("pointerdown", 100));
    fireEvent(region(), pointer("pointerup", 300));
    expect(activeName()).toContain("Game One");
  });

  it("snaps back without changing slide under the swipe threshold", () => {
    setup();
    fireEvent(region(), pointer("pointerdown", 300));
    fireEvent(region(), pointer("pointermove", 285));
    expect(track().style.transform).toContain("-15px");
    fireEvent(region(), pointer("pointerup", 285));
    expect(activeName()).toContain("Game One");
    expect(track().style.transform).toBe("translateX(calc(0% + 0px))");
  });

  it("does not open the game when the pointerup was a swipe", () => {
    const navigate = setup();
    fireEvent(region(), pointer("pointerdown", 300));
    fireEvent(region(), pointer("pointerup", 100));
    fireEvent.click(screen.getByRole("button", { name: /open game two/i }));
    expect(navigate).not.toHaveBeenCalled();
  });
});

describe("autoplay", () => {
  // timer callbacks fire outside React's act() in jsdom, so advance inside act
  const advance = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

  it("auto-advances with wrap-around every autoplaySec seconds", () => {
    vi.useFakeTimers();
    setup({ autoplaySec: 2 });
    expect(activeName()).toContain("Game One");

    advance(2000);
    expect(activeName()).toContain("Game Two");
    advance(2000);
    expect(activeName()).toContain("Game Three");
    advance(2000);
    expect(activeName()).toContain("Game One"); // wrapped
  });

  it("stays put when autoplaySec is 0 (off)", () => {
    vi.useFakeTimers();
    setup({ autoplaySec: 0 });
    advance(60_000);
    expect(activeName()).toContain("Game One");
  });

  it("resets the timer on manual navigation", () => {
    vi.useFakeTimers();
    setup({ autoplaySec: 2 });
    advance(1500);
    fireEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeName()).toContain("Game Two");
    advance(1500); // 3s since the manual move's slide: not yet
    expect(activeName()).toContain("Game Two");
    advance(500);
    expect(activeName()).toContain("Game Three");
  });

  it("pauses on hover and resumes on leave", () => {
    vi.useFakeTimers();
    setup({ autoplaySec: 2 });
    fireEvent.mouseEnter(region());
    advance(10_000);
    expect(activeName()).toContain("Game One");
    fireEvent.mouseLeave(region());
    advance(2000);
    expect(activeName()).toContain("Game Two");
  });

  it("pauses while a pointer drag is in flight", () => {
    vi.useFakeTimers();
    setup({ autoplaySec: 2 });
    fireEvent(region(), pointer("pointerdown", 300));
    advance(10_000);
    expect(activeName()).toContain("Game One");
    fireEvent(region(), pointer("pointerup", 300)); // below threshold: snap back
    advance(2000);
    expect(activeName()).toContain("Game Two");
  });
});

describe("hero vs compact", () => {
  it("fills the slide with hero art when wide, compact row when narrow", () => {
    const withArt = (name: string) => ({ ...game(9, name), sgdb_cover_url: "https://cdn.example/sgdb.jpg" });
    const { unmount } = render(
      <LastPlayedWidget {...ctx([withArt("Hero Game")])} count={5} autoplaySec={0} wide />,
    );
    expect(region().querySelector("img.absolute")).not.toBeNull();
    unmount();

    render(<LastPlayedWidget {...ctx([withArt("Narrow Game")])} count={5} autoplaySec={0} wide={false} />);
    expect(region().querySelector("img.absolute")).toBeNull();
    expect(region().querySelector("img")).not.toBeNull();
  });
});
