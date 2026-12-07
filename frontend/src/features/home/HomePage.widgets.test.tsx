import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ChaseListItem, Game, HomeLayout, MilestonesResponse, PlatformSummary } from "../../types";
import { LAYOUT_SCHEMA_VERSION } from "../../dashboard/layout";

vi.mock("../../api", () => ({
  api: {
    accounts: vi.fn(),
    milestones: vi.fn(),
    games: vi.fn(),
    chaseList: vi.fn(),
    profile: vi.fn(),
    updateHomeLayout: vi.fn(),
    familyRecent: vi.fn(),
    summary: vi.fn(),
  },
}));

// The layout hook shouts through a toast when a save fails; these tests render
// HomePage without the app's ToastProvider, and one of them asserts the shout.
const toast = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
  achievement: vi.fn(),
}));
vi.mock("../../lib/toast", () => ({ useToast: () => toast }));

// imported after the mocks so HomePage picks up the stubs
const { api } = await import("../../api");
const { HomePage } = await import("./HomePage");

// recharts' ResponsiveContainer needs ResizeObserver, which jsdom doesn't have
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as Record<string, unknown>).ResizeObserver ??= ResizeObserverStub;

const game = (over: Partial<Game> = {}): Game => ({
  platform_game_id: 7,
  platform: "steam",
  platform_app_id: "app-7",
  name: "Elden Ring",
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  guide_url: null,
  igdb_cover_url: null,
  playtime_minutes: 750,
  earned_achievements: 30,
  total_achievements: 50,
  completion_pct: 60,
  last_played_at: "2026-03-01T20:00:00Z",
  hltb_remaining: null,
  canonical_game_id: null,
  canonical_name: null,
  deck: null,
  ...over,
});

const chaseItem = (over: Partial<ChaseListItem> = {}): ChaseListItem => ({
  platform_game_id: 1,
  platform_ach_id: "a",
  name: "Rarest",
  icon_url: null,
  rarity_pct: 1.5,
  game_name: "Some Game",
  platform: "steam",
  ...over,
});

const milestones = (): MilestonesResponse => ({
  achievements: {
    reached: [],
    next: { threshold: 100, current: 3, remaining: 97, tier: "bronze", points: 100 },
    points_earned: 0,
  },
  mastered: {
    reached: [],
    next: { threshold: 1, current: 0, remaining: 1, tier: "bronze", points: 100 },
    points_earned: 0,
  },
});

const platform = (over: Partial<PlatformSummary> = {}): PlatformSummary => ({
  platform: "steam",
  games: 42,
  earned: 300,
  possible: 600,
  pct: 50,
  total_playtime_minutes: 2400,
  last_sync: null,
  most_played: false,
  ...over,
});

/**
 * Title bar order of the widget cards — what "the layout" actually produces.
 * The picker's own heading is not a card, so it's filtered out.
 */
function cardTitles(): string[] {
  return screen
    .getAllByRole("heading", { level: 2 })
    .map((h) => h.textContent ?? "")
    .filter((t) => t !== "Widgets");
}

/** The engine grid cell a title bar belongs to (carries data-x/y/w/h). */
function cellOf(title: string): HTMLElement {
  const cell = screen.getByRole("heading", { name: title }).closest(".dashboard-cell");
  if (!cell) throw new Error(`no grid cell around "${title}"`);
  return cell as HTMLElement;
}

/** The card itself, whichever mode it's drawn in. */
function cardFor(title: string): HTMLElement {
  const card = screen.getByRole("heading", { name: title }).closest(".rounded-card");
  if (!card) throw new Error(`no card around "${title}"`);
  return card as HTMLElement;
}

/** The carousel slide currently shown. */
function activeSlideName(): string {
  const region = screen.getByRole("region", { name: /recently played games/i });
  return (region.querySelector('[data-active="true"]') as HTMLElement)?.textContent ?? "";
}

function setup({
  layout = null as HomeLayout | null,
  chase = [chaseItem()],
  wins = [game({ platform_game_id: 3, name: "Nearly Done", completion_pct: 90 })],
  recent = [game({ last_played_at: null })],
  unlocks = { events: [], you_share: false },
  platforms = [platform()],
}: {
  layout?: HomeLayout | null;
  chase?: ChaseListItem[];
  wins?: Game[];
  recent?: Game[];
  unlocks?: { events: unknown[]; you_share: boolean };
  platforms?: PlatformSummary[];
} = {}) {
  vi.mocked(api.accounts).mockResolvedValue([{ id: 1 }] as never);
  vi.mocked(api.milestones).mockResolvedValue(milestones() as never);
  // quick wins and the last-played lookup are two different /api/games calls,
  // told apart by their sort
  vi.mocked(api.games).mockImplementation((async (q: { sort?: string }) =>
    q.sort === "recent"
      ? { total: recent.length, page: 1, page_size: 5, games: recent }
      : { total: wins.length, page: 1, page_size: 200, games: wins }) as never);
  vi.mocked(api.chaseList).mockResolvedValue(chase as never);
  vi.mocked(api.profile).mockResolvedValue({
    display_name: null,
    avatar_url: null,
    background_url: null,
    share_stats: false,
    home_layout: layout,
  } as never);
  // the unlock feed is DB-backed and newest-first already
  vi.mocked(api.familyRecent).mockResolvedValue(unlocks as never);
  vi.mocked(api.summary).mockResolvedValue({ by_platform: platforms } as never);
  vi.mocked(api.updateHomeLayout).mockImplementation((async (l: HomeLayout) => ({
    home_layout: l,
  })) as never);

  return render(
    <MemoryRouter>
      <HomePage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  // the layout save is debounced; these tests wait it out instead of faking
  // timers, because userEvent + fake timers hides real interaction bugs
  vi.useRealTimers();
});

describe("the widget grid", () => {
  it("renders the registry's default layout when nothing was ever saved", async () => {
    setup({ layout: null });

    await screen.findByRole("heading", { name: "Milestones" });
    expect(cardTitles()).toEqual(["Milestones", "Quick wins", "Chase list"]);
    // the engine owns placement: each card sits in its own grid item, and the
    // default span is a full-width 6x3 so each takes its own row
    expect(document.querySelectorAll(".react-grid-item").length).toBe(3);
    expect(cellOf("Milestones").dataset).toMatchObject({ x: "0", y: "0", w: "6", h: "3" });
    expect(cellOf("Quick wins").dataset.y).toBe("3");
    expect(cellOf("Chase list").dataset.y).toBe("6");
  });

  it("renders the saved order, not the registry order", async () => {
    setup({ layout: { order: ["chase-list", "milestones"], hidden: [] } });

    await screen.findByRole("heading", { name: "Chase list" });
    // quick-wins is appended: it's on by default and this saved layout never
    // mentioned it
    expect(cardTitles()).toEqual(["Chase list", "Milestones", "Quick wins"]);
  });

  it("renders saved grid positions", async () => {
    setup({
      layout: {
        order: ["milestones", "quick-wins", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
        widgets: {
          milestones: { x: 0, y: 0, w: 3, h: 3 },
          "quick-wins": { x: 3, y: 0, w: 3, h: 3 },
          "chase-list": { x: 0, y: 3, w: 6, h: 3 },
        },
      },
    });

    await screen.findByRole("heading", { name: "Milestones" });
    expect(cellOf("Milestones").dataset).toMatchObject({ x: "0", y: "0", w: "3", h: "3" });
    expect(cellOf("Quick wins").dataset).toMatchObject({ x: "3", y: "0", w: "3" });
    expect(cellOf("Chase list").dataset).toMatchObject({ x: "0", y: "3", w: "6" });
  });

  it("does not render a hidden widget", async () => {
    setup({ layout: { order: ["milestones", "quick-wins", "chase-list"], hidden: ["quick-wins"] } });

    await screen.findByRole("heading", { name: "Milestones" });
    expect(cardTitles()).toEqual(["Milestones", "Chase list"]);
  });

  it("falls back to the default dashboard when the saved layout is unusable", async () => {
    // e.g. a widget id this build no longer ships, and nothing else
    setup({ layout: { order: ["trophy-cabinet"], hidden: [] } });

    await screen.findByRole("heading", { name: "Milestones" });
    expect(cardTitles()).toContain("Quick wins");
    expect(cardTitles()).toContain("Chase list");
  });

  it("drops an empty panel instead of drawing an empty card", async () => {
    setup({ chase: [] });

    await screen.findByRole("heading", { name: "Milestones" });
    expect(screen.queryByRole("heading", { name: "Chase list" })).not.toBeInTheDocument();
  });

  it("says the dashboard is empty when every widget was hidden", async () => {
    // all three defaults, or normalize would re-add the ones the
    // stored layout never mentioned
    setup({
      layout: {
        order: ["milestones", "quick-wins", "chase-list"],
        hidden: ["milestones", "quick-wins", "chase-list"],
      },
    });

    expect(await screen.findByText(/Your dashboard is empty/)).toBeInTheDocument();
  });
});

describe("the opt-in widgets", () => {
  it("shows the last-played game with its playtime and completion", async () => {
    setup({
      layout: { order: ["last-played"], hidden: [] },
      recent: [game()],
    });

    await screen.findByRole("heading", { name: "Last played" });
    const card = cardFor("Last played");
    expect(within(card).getByText("Elden Ring")).toBeInTheDocument();
    expect(within(card).getByText("12h 30m")).toBeInTheDocument();
    expect(within(card).getByText("60%")).toBeInTheDocument();
    expect(within(card).getByText("30 of 50 achievements")).toBeInTheDocument();
    // the cover block is one big button, so it needs its own name
    expect(within(card).getByLabelText(/open elden ring/i)).toBeInTheDocument();
  });

  it("has no last-played card when nothing has been played", async () => {
    // "recent" sorts NULLS LAST, so a library of untouched games yields null
    setup({ layout: { order: ["milestones", "last-played"], hidden: [] }, recent: [game({ last_played_at: null })] });

    await screen.findByRole("heading", { name: "Milestones" });
    expect(screen.queryByRole("heading", { name: "Last played" })).not.toBeInTheDocument();
  });

  it("lists recent unlocks newest first within the day window", async () => {
    setup({
      layout: { order: ["recent-unlocks"], hidden: [] },
      unlocks: {
        events: [
          {
            unlocked_at: "2026-03-02T10:00:00Z",
            game_name: "Newer Game",
            platform: "steam",
            platform_game_id: 2,
            achievement_name: "Newer Unlock",
            icon_url: null,
            points: 20,
            username: "player",
            display_name: null,
            avatar_url: null,
            is_you: true,
          },
          {
            unlocked_at: "2026-03-01T10:00:00Z",
            game_name: "Older Game",
            platform: "steam",
            platform_game_id: 1,
            achievement_name: "Older Unlock",
            icon_url: null,
            points: 10,
            username: "kid",
            display_name: "Kiddo",
            avatar_url: null,
            is_you: false,
          },
        ],
        you_share: true,
      },
    });

    await screen.findByText("Newer Unlock");
    const names = screen.getAllByText(/Newer Unlock|Older Unlock/).map((n) => n.textContent);
    expect(names).toEqual(["Newer Unlock", "Older Unlock"]);
    // whose unlock it was, since the panel spans the household
    expect(screen.getByText(/Kiddo · Older Game/)).toBeInTheDocument();
    expect(screen.getByText(/You · Newer Game/)).toBeInTheDocument();
    // default window is 7 days, fetched from the DB-backed endpoint
    expect(screen.getByText("Last 7 days")).toBeInTheDocument();
    expect(api.familyRecent).toHaveBeenCalledWith(7, 10);
  });

  it("fetches the unlock feed with the widget's saved day window", async () => {
    setup({
      layout: {
        order: ["recent-unlocks"],
        hidden: [],
        widgets: { "recent-unlocks": { settings: { days: 30 } } },
      },
      unlocks: {
        events: [
          {
            unlocked_at: "2026-03-02T10:00:00Z",
            game_name: "Some Game",
            platform: "steam",
            platform_game_id: 2,
            achievement_name: "An Unlock",
            icon_url: null,
            points: 20,
            username: "player",
            display_name: null,
            avatar_url: null,
            is_you: true,
          },
        ],
        you_share: true,
      },
    });

    await screen.findByRole("heading", { name: "Recent unlocks" });
    expect(screen.getByText("Last 30 days")).toBeInTheDocument();
    expect(api.familyRecent).toHaveBeenCalledWith(30, 10);
  });

  it("breaks completion down per platform", async () => {
    setup({
      layout: { order: ["platform-breakdown"], hidden: [] },
      platforms: [
        platform({ platform: "steam", games: 42, earned: 300, possible: 600, pct: 50 }),
        platform({ platform: "psn", games: 7, earned: 10, possible: 20, pct: 25 }),
      ],
    });

    await screen.findByRole("heading", { name: "Platform breakdown" });
    const card = cardFor("Platform breakdown");
    expect(within(card).getByText("Steam")).toBeInTheDocument();
    expect(within(card).getByText("PlayStation")).toBeInTheDocument();
    expect(within(card).getByText("50%")).toBeInTheDocument();
    expect(within(card).getByText("25%")).toBeInTheDocument();
    expect(within(card).getByText("300 / 600 achievements")).toBeInTheDocument();
    expect(within(card).getByText("42 games")).toBeInTheDocument();
  });
});

describe("customize mode", () => {
  it("shows an empty panel with its hint so it can still be managed", async () => {
    setup({ chase: [] });
    await screen.findByRole("heading", { name: "Milestones" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));

    expect(screen.getByRole("heading", { name: "Chase list" })).toBeInTheDocument();
    expect(screen.getByText("Nothing to chase in your current games.")).toBeInTheDocument();
  });

  it("exposes the engine's drag handle on each card, only in customize mode", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });
    expect(document.querySelector(".dashboard-drag-handle")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    expect(document.querySelectorAll(".dashboard-drag-handle").length).toBe(3);
  });

  it("gives every widget card a tone chip in its title bar", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });

    // each title bar icon sits in a gradient chip (bg-gradient-to-br)
    const chips = document.querySelectorAll(".dashboard-cell .bg-gradient-to-br");
    expect(chips.length).toBe(3);
  });

  it("adds a widget from the picker and saves the layout", async () => {
    setup({ layout: null, recent: [game()] });
    await screen.findByRole("heading", { name: "Milestones" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    const picker = screen.getByRole("group", { name: /customize dashboard/i });
    await userEvent.click(within(picker).getByRole("checkbox", { name: /last played/i }));

    expect(await screen.findByRole("heading", { name: "Last played" })).toBeInTheDocument();
    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenCalledWith({
        order: ["milestones", "quick-wins", "chase-list", "last-played"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
      }),
    );
  });

  it("removes a widget from its card and saves the layout", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: "Hide Quick wins" }));

    expect(screen.queryByRole("heading", { name: "Quick wins" })).not.toBeInTheDocument();
    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenCalledWith({
        order: ["milestones", "quick-wins", "chase-list"],
        hidden: ["quick-wins"],
        version: LAYOUT_SCHEMA_VERSION,
      }),
    );
  });

  it("reorders with the arrow buttons (a grid-cell swap) and saves positions", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    // the first card can't go up, the last can't go down
    expect(screen.getByRole("button", { name: "Move Milestones up" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Move Chase list down" })).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: "Move Quick wins up" }));

    expect(cardTitles()).toEqual(["Quick wins", "Milestones", "Chase list"]);
    // the swap is in the grid cells, not just the title order
    expect(cellOf("Quick wins").dataset.y).toBe("0");
    expect(cellOf("Milestones").dataset.y).toBe("3");
    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenCalledWith({
        order: ["quick-wins", "milestones", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
        widgets: {
          "quick-wins": { x: 0, y: 0, w: 6, h: 3 },
          milestones: { x: 0, y: 3, w: 6, h: 3 },
          "chase-list": { x: 0, y: 6, w: 6, h: 3 },
        },
      }),
    );
  });

  it("resets to the shipped layout", async () => {
    setup({ layout: { order: ["chase-list", "milestones"], hidden: ["milestones"] } });
    await screen.findByRole("heading", { name: "Chase list" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: /reset to default/i }));

    expect(cardTitles()).toEqual(["Milestones", "Quick wins", "Chase list"]);
    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenCalledWith({
        order: ["milestones", "quick-wins", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
      }),
    );
  });

  it("leaves customize mode on Done", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    expect(screen.getByRole("group", { name: /customize dashboard/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("group", { name: /customize dashboard/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /hide milestones/i })).not.toBeInTheDocument();
  });

  it("rolls back and complains when the save fails", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });
    vi.mocked(api.updateHomeLayout).mockRejectedValue(new Error("500"));

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: "Hide Quick wins" }));
    // optimistic: gone straight away
    expect(screen.queryByRole("heading", { name: "Quick wins" })).not.toBeInTheDocument();

    // then the PATCH fails and the server's copy comes back
    expect(await screen.findByRole("heading", { name: "Quick wins" })).toBeInTheDocument();
    expect(toast.error).toHaveBeenCalledWith(expect.stringMatching(/dashboard layout/i));
  });

  it("does not render customize controls outside customize mode", async () => {
    setup({ layout: null });
    await screen.findByRole("heading", { name: "Milestones" });

    expect(screen.queryByRole("button", { name: /hide milestones/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /move milestones up/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /customize dashboard/i })).not.toBeInTheDocument();
  });
});

describe("widget sizing", () => {
  it("sets width and height from the settings panel steppers (keyboard path)", async () => {
    setup({
      layout: {
        order: ["quick-wins", "milestones", "chase-list"],
        hidden: [],
        widgets: { "quick-wins": { w: 2, h: 2 } },
      },
    });
    await screen.findByRole("heading", { name: "Milestones" });
    expect(cellOf("Quick wins").dataset).toMatchObject({ w: "2", h: "2" });

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: "Settings for Quick wins" }));

    fireEvent.change(screen.getByLabelText("Width of Quick wins in columns"), { target: { value: "4" } });
    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenLastCalledWith({
        order: ["quick-wins", "milestones", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
        widgets: { "quick-wins": { w: 4, h: 2 } },
      }),
    );
    expect(cellOf("Quick wins").dataset.w).toBe("4");
  });

  it("clamps a stored span to the grid bounds", async () => {
    setup({
      layout: {
        order: ["milestones", "quick-wins", "chase-list"],
        hidden: [],
        widgets: { milestones: { w: 99, h: 99 } }, // hand-edited row
      },
    });
    await screen.findByRole("heading", { name: "Milestones" });
    expect(cellOf("Milestones").dataset).toMatchObject({ w: "6", h: "8" });
  });
});

describe("per-widget settings", () => {
  it("changes the last-played carousel size from the settings panel", async () => {
    setup({ layout: { order: ["last-played"], hidden: [] }, recent: [game()] });
    await screen.findByRole("heading", { name: "Last played" });
    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: "Settings for Last played" }));

    const input = screen.getByLabelText("Games in the carousel");
    fireEvent.change(input, { target: { value: "8" } });

    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenLastCalledWith({
        // normalize appends the default-visible widgets the saved order never mentioned
        order: ["last-played", "milestones", "quick-wins", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
        widgets: { "last-played": { settings: { count: 8 } } },
      }),
    );
  });

  it("sets the carousel auto-advance interval from the settings panel", async () => {
    setup({ layout: { order: ["last-played"], hidden: [] }, recent: [game()] });
    await screen.findByRole("heading", { name: "Last played" });
    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: "Settings for Last played" }));

    fireEvent.change(screen.getByLabelText("Auto-advance (sec)"), { target: { value: "0" } });

    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenLastCalledWith({
        order: ["last-played", "milestones", "quick-wins", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
        widgets: { "last-played": { settings: { autoplaySec: 0 } } },
      }),
    );
  });

  it("switches the platform breakdown to a pie chart from the settings panel", async () => {
    setup({ layout: { order: ["platform-breakdown"], hidden: [] }, platforms: [platform()] });
    await screen.findByRole("heading", { name: "Platform breakdown" });
    // the default view is the list
    expect(screen.getByRole("button", { name: /show steam games/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /customize/i }));
    await userEvent.click(screen.getByRole("button", { name: "Settings for Platform breakdown" }));
    await userEvent.selectOptions(screen.getByLabelText("Chart"), "pie");

    await waitFor(() =>
      expect(api.updateHomeLayout).toHaveBeenLastCalledWith({
        order: ["platform-breakdown", "milestones", "quick-wins", "chase-list"],
        hidden: [],
        version: LAYOUT_SCHEMA_VERSION,
        widgets: { "platform-breakdown": { settings: { chart: "pie" } } },
      }),
    );
  });

  it("renders a saved chart mode instead of the list", async () => {
    setup({
      layout: {
        order: ["platform-breakdown"],
        hidden: [],
        widgets: { "platform-breakdown": { settings: { chart: "donut" } } },
      },
      platforms: [platform(), platform({ platform: "psn", pct: 25, earned: 5, possible: 20, games: 7 })],
    });

    await screen.findByRole("heading", { name: "Platform breakdown" });
    // chart mode: an img-role chart plus an HTML legend, no list rows
    expect(screen.getByRole("img", { name: /donut chart/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /show steam games/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /steam 50%/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /playstation 25%/i })).toBeInTheDocument();
  });

  it("puts the legend beside the pie chart, not below it", async () => {
    setup({
      layout: {
        order: ["platform-breakdown"],
        hidden: [],
        widgets: { "platform-breakdown": { settings: { chart: "pie" } } },
      },
      platforms: [platform(), platform({ platform: "psn", pct: 25, earned: 5, possible: 20, games: 7 })],
    });

    await screen.findByRole("heading", { name: "Platform breakdown" });
    const chart = screen.getByRole("img", { name: /pie chart/i });
    const legend = screen.getByRole("list");
    // chart and legend are siblings in one flex row
    expect(chart.parentElement).toHaveClass("flex");
    expect(chart.parentElement).toContainElement(legend);
    expect(legend).toHaveClass("flex-col");
  });
});

describe("the last-played carousel", () => {
  const threeGames = [
    game({ platform_game_id: 1, name: "Game One" }),
    game({ platform_game_id: 2, name: "Game Two" }),
    game({ platform_game_id: 3, name: "Game Three" }),
  ];

  const region = () => screen.getByRole("region", { name: /recently played games/i });
  const track = () => screen.getByTestId("lp-track") as HTMLElement;
  const pointer = (type: string, x: number) =>
    new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: 0 });

  it("pages through the last games with the arrow buttons", async () => {
    setup({ layout: { order: ["last-played"], hidden: [] }, recent: threeGames });
    await screen.findByRole("heading", { name: "Last played" });

    expect(activeSlideName()).toContain("Game One");
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous game" })).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeSlideName()).toContain("Game Two");
    expect(screen.getByText("2 / 3")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeSlideName()).toContain("Game Three");
    expect(screen.getByRole("button", { name: "Next game" })).toBeDisabled();
  });

  it("swipes gradually: the track follows the pointer, then snaps on release", async () => {
    setup({ layout: { order: ["last-played"], hidden: [] }, recent: threeGames });
    await screen.findByRole("heading", { name: "Last played" });

    fireEvent(region(), pointer("pointerdown", 300));
    fireEvent(region(), pointer("pointermove", 200));
    // live tracking: 100px left of the current slide, no transition
    expect(track().style.transform).toBe("translateX(calc(0% + -100px))");
    expect(track().style.transition).toBe("none");

    fireEvent(region(), pointer("pointerup", 100));
    // released past the threshold: snapped to slide 2 with an animated snap
    expect(activeSlideName()).toContain("Game Two");
    expect(track().style.transform).toBe("translateX(calc(-100% + 0px))");
    expect(track().style.transition).toContain("transform");
  });

  it("ignores a small pointer drag (under the swipe threshold)", async () => {
    setup({ layout: { order: ["last-played"], hidden: [] }, recent: threeGames });
    await screen.findByRole("heading", { name: "Last played" });

    fireEvent(region(), pointer("pointerdown", 300));
    fireEvent(region(), pointer("pointerup", 285));
    expect(activeSlideName()).toContain("Game One");
    expect(track().style.transform).toBe("translateX(calc(0% + 0px))");
  });

  it("fills the whole card with the hero art on a wide widget", async () => {
    setup({
      layout: { order: ["last-played"], hidden: [], widgets: { "last-played": { w: 6 } } },
      recent: [game({ platform_game_id: 9, name: "Hero Game", sgdb_cover_url: "https://cdn.example/sgdb.jpg" })],
    });
    await screen.findByRole("heading", { name: "Last played" });
    const card = cardFor("Last played");

    // hero mode: full-bleed cover image
    const heroImg = card.querySelector("img.absolute") as HTMLImageElement | null;
    expect(heroImg).not.toBeNull();
    expect(heroImg?.src).toContain("sgdb.jpg");
    expect(within(card).getByText("Hero Game")).toBeInTheDocument();
  });

  it("keeps the compact row on a narrow widget", async () => {
    setup({
      layout: { order: ["last-played"], hidden: [], widgets: { "last-played": { w: 1 } } },
      recent: [game({ platform_game_id: 9, name: "Narrow Game", sgdb_cover_url: "https://cdn.example/sgdb.jpg" })],
    });
    await screen.findByRole("heading", { name: "Last played" });
    const card = cardFor("Last played");

    expect(card.querySelector("img.absolute")).toBeNull();
    expect(card.querySelector("img")?.getAttribute("src")).toContain("sgdb.jpg");
    expect(within(card).getByText("Narrow Game")).toBeInTheDocument();
  });

  it("caps the carousel at the saved count setting", async () => {
    setup({
      layout: { order: ["last-played"], hidden: [], widgets: { "last-played": { settings: { count: 2 } } } },
      recent: threeGames,
    });
    await screen.findByRole("heading", { name: "Last played" });

    expect(screen.getByText("1 / 2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(activeSlideName()).toContain("Game Two");
    expect(screen.getByRole("button", { name: "Next game" })).toBeDisabled();
  });
});
