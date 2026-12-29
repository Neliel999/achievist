import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { GamesQuery } from "../../api";
import type { Game, GameDeck, GamesResponse, GroupingSuggestion } from "../../types";
import { ToastProvider } from "../../lib/toast";
import { platformLabel } from "../../lib/platforms";

vi.mock("../../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    accounts: vi.fn(),
    games: vi.fn(),
    psnConsoles: vi.fn(),
    groupGames: vi.fn(),
    ungroupGames: vi.fn(),
    groupingSuggestions: vi.fn(),
    dismissGroupingSuggestion: vi.fn(),
  },
}));

// imported after the mock so GamesPage picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { GamesPage } = await import("./GamesPage.tsx");

const gog: Game = {
  type: "game",
  platform_game_id: 2,
  platform: "gog",
  platform_app_id: "200",
  name: "Hades Deluxe Edition",
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  igdb_cover_url: null,
  playtime_minutes: 5,
  earned_achievements: 8,
  total_achievements: 10,
  completion_pct: 80,
  last_played_at: null,
  hltb_remaining: null,
  canonical_game_id: 1,
  canonical_name: "Hades Deluxe Edition",
};
const steam: Game = { ...gog, platform_game_id: 1, platform: "steam", platform_app_id: "100", name: "Hades", completion_pct: 50, earned_achievements: 5 };
const deckItem: GameDeck = {
  type: "deck",
  canonical_game_id: 1,
  name: "Hades Deluxe Edition",
  icon_url: null,
  sgdb_cover_url: null,
  cover_url: null,
  playtime_minutes: 15,
  completion_pct: 80,
  progress: { earned: 1, total: 2, pct: 50 },
  members: [gog, steam],
};
const lone: Game = { ...gog, platform_game_id: 3, platform: "steam", name: "Long Game", canonical_game_id: null, canonical_name: null };
const suggestion: GroupingSuggestion = {
  games: [
    { platform_game_id: 4, platform: "psn", psn_console: "PS5", name: "Hades", completion_pct: 10, aliases: [], canonical_game_id: null, igdb_id: null, igdb_name: null },
    { platform_game_id: 5, platform: "xbox", psn_console: null, name: "Hades Deluxe", completion_pct: 0, aliases: [], canonical_game_id: null, igdb_id: null, igdb_name: null },
  ],
};

// The page keeps the expanded deck in the URL; read it back out here.
let currentSearch = "";
function SearchProbe() {
  currentSearch = useLocation().search;
  return null;
}

function renderGames(suggestions: GroupingSuggestion[] = [], client?: QueryClient, initialEntry = "/") {
  vi.mocked(api.accounts).mockResolvedValue([{ id: 1, platform: "steam" }] as never);
  vi.mocked(api.psnConsoles).mockResolvedValue({ consoles: [] });
  vi.mocked(api.groupGames).mockResolvedValue({ canonical_game_id: 9 });
  vi.mocked(api.ungroupGames).mockResolvedValue({ ungrouped: 1 });
  vi.mocked(api.groupingSuggestions).mockResolvedValue({ suggestions });
  vi.mocked(api.dismissGroupingSuggestion).mockResolvedValue({ dismissed: 1 });
  const QueryWrapper = createQueryWrapper(client);
  return render(
    <QueryWrapper>
      <MemoryRouter initialEntries={[initialEntry]}>
        <ToastProvider>
          <SearchProbe />
          <GamesPage summary={null} />
        </ToastProvider>
      </MemoryRouter>
    </QueryWrapper>,
  );
}

function setup(suggestions: GroupingSuggestion[] = [], gamesError?: Error) {
  if (gamesError) vi.mocked(api.games).mockRejectedValue(gamesError);
  else vi.mocked(api.games).mockResolvedValue({ total: 2, page: 1, page_size: 24, games: [deckItem, lone] });
  return renderGames(suggestions);
}

const frontCard = () => screen.getAllByRole("heading", { level: 3, name: "Hades Deluxe Edition" })[0];

// jsdom has no IntersectionObserver. Each instance records itself so a test
// can drive the sentinel's intersection the way a real scroll would.
type Observed = { callback: IntersectionObserverCallback; el: Element };
const observers: Observed[] = [];
class MockIntersectionObserver {
  root = null;
  rootMargin = "";
  thresholds = [];
  private callback: IntersectionObserverCallback;
  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback;
  }
  observe(el: Element) {
    observers.push({ callback: this.callback, el });
  }
  disconnect() {
    for (let i = observers.length - 1; i >= 0; i--) {
      if (observers[i].callback === this.callback) observers.splice(i, 1);
    }
  }
  unobserve() {}
  takeRecords() {
    return [];
  }
}

function intersectSentinel() {
  const active = observers.filter((o) => o.el.isConnected);
  act(() => {
    for (const o of active) {
      o.callback(
        [{ isIntersecting: true, target: o.el } as IntersectionObserverEntry],
        {} as IntersectionObserver,
      );
    }
  });
}

function gameWithId(id: number, name: string): Game {
  return {
    ...gog,
    platform_game_id: id,
    platform_app_id: String(id),
    name,
    canonical_game_id: null,
    canonical_name: null,
  };
}

function gamesPage(page: number, total: number, prefix: string, idBase: number): GamesResponse {
  const pageSize = 24;
  const start = (page - 1) * pageSize;
  const count = Math.max(0, Math.min(pageSize, total - start));
  return {
    total,
    page,
    page_size: pageSize,
    games: Array.from({ length: count }, (_, i) => gameWithId(idBase + start + i, `${prefix} ${start + i + 1}`)),
  };
}

// The scroll-restore marker lives in sessionStorage; clear it so one test's
// state can't leak into the next test's initial render (the restore effect
// reads sessionStorage on mount).
beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  observers.length = 0;
  globalThis.IntersectionObserver = MockIntersectionObserver as unknown as typeof IntersectionObserver;
});

describe("GamesPage decks", () => {
  it("expands a deck on card click and collapses on a second click", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    fireEvent.click(frontCard());
    await waitFor(() => expect(currentSearch).toBe("?deck=1"));
    // one card per platform, under the front card that stays where it was
    expect(screen.getByRole("heading", { level: 3, name: "Hades" })).toBeInTheDocument();
    // (the front card and the GOG entry share the canonical name)
    expect(screen.getAllByRole("heading", { level: 3, name: "Hades Deluxe Edition" })).toHaveLength(2);
    // the other game keeps its slot but is hidden while only that game is shown
    expect(screen.getByRole("heading", { level: 3, name: "Long Game" }).closest("div.invisible")).not.toBeNull();

    fireEvent.click(frontCard());
    await waitFor(() => expect(currentSearch).toBe(""));
    // fan members animate out (AnimatePresence exit) before unmounting
    await waitFor(() => expect(screen.queryByRole("heading", { level: 3, name: "Hades" })).not.toBeInTheDocument());
    expect(screen.getByRole("heading", { level: 3, name: "Long Game" }).closest("div.invisible")).toBeNull();
  });

  it("renders the deck front with its per-platform strip", async () => {
    setup();
    expect(await screen.findByLabelText(`${platformLabel("gog")!} 80%`)).toBeInTheDocument();
    expect(screen.getByLabelText(`${platformLabel("steam")!} 50%`)).toBeInTheDocument();
  });

  it("changing the sort puts it in the URL and refetches with the new sort", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    fireEvent.click(screen.getByRole("button", { name: "Completion" }));
    await waitFor(() => expect(currentSearch).toContain("sort=completion"));
    await waitFor(() =>
      expect(vi.mocked(api.games).mock.calls.some((c) => (c[0] as { sort?: string })?.sort === "completion")).toBe(true),
    );
  });

  it("collapses the expanded deck on a click outside the deck card, but not inside it", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    fireEvent.click(frontCard());
    await waitFor(() => expect(currentSearch).toBe("?deck=1"));
    expect(screen.getByRole("heading", { level: 3, name: "Hades" })).toBeInTheDocument();

    // a click inside the expanded deck (its data-deck-expanded wrapper) is not
    // an outside click, so the fan stays open
    const expandedWrapper = frontCard().closest("[data-deck-expanded]");
    expect(expandedWrapper).not.toBeNull();
    fireEvent.click(expandedWrapper!);
    expect(currentSearch).toBe("?deck=1");

    // a click anywhere else clears ?deck= and the fan exits
    fireEvent.click(document.body);
    await waitFor(() => expect(currentSearch).toBe(""));
    await waitFor(() => expect(screen.queryByRole("heading", { level: 3, name: "Hades" })).not.toBeInTheDocument());
  });

  it("keeps the expanded deck open through a pointerdown-only gesture (scrolling) and collapses it on click", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    fireEvent.click(frontCard());
    await waitFor(() => expect(currentSearch).toBe("?deck=1"));

    // On a touch screen the press that starts a scroll fires pointerdown but
    // never click; it must not collapse the fan the tap just opened.
    fireEvent.pointerDown(document.body);
    expect(currentSearch).toBe("?deck=1");
    expect(screen.getByRole("heading", { level: 3, name: "Hades" })).toBeInTheDocument();

    fireEvent.click(document.body);
    await waitFor(() => expect(currentSearch).toBe(""));
  });
});

describe("GamesPage grouping mode", () => {
  it("groups the selected games, a deck's front card standing for all its members", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    fireEvent.click(screen.getByTitle("Group games"));
    expect(screen.getByText("0 selected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Group selected" })).toBeDisabled();

    fireEvent.click(frontCard());
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("heading", { level: 3, name: "Long Game" }));
    expect(screen.getByText("3 selected")).toBeInTheDocument();

    const callsBefore = vi.mocked(api.games).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Group selected" }));
    await waitFor(() => expect(api.groupGames).toHaveBeenCalledTimes(1));
    const ids = vi.mocked(api.groupGames).mock.calls[0][0];
    expect(ids).toHaveLength(3);
    expect(ids).toEqual(expect.arrayContaining([1, 2, 3]));
    // select mode ends and the library reloads with the new grouping
    await waitFor(() => expect(screen.queryByText("3 selected")).not.toBeInTheDocument());
    expect(vi.mocked(api.games).mock.calls.length).toBeGreaterThan(callsBefore);
    expect(await screen.findByText("Grouped 3 games")).toBeInTheDocument();
  });

  it("ungroups the selected games", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    fireEvent.click(screen.getByTitle("Group games"));
    fireEvent.click(screen.getByRole("heading", { level: 3, name: "Long Game" }));
    fireEvent.click(screen.getByRole("button", { name: "Ungroup selected" }));

    await waitFor(() => expect(api.ungroupGames).toHaveBeenCalledWith([3]));
  });
});

describe("GamesPage grouping suggestions", () => {
  it("offers the backend's suggestions and reloads the library after accepting one", async () => {
    setup([suggestion]);

    fireEvent.click(await screen.findByRole("button", { name: "1 suggestion" }));
    expect(screen.getByRole("heading", { level: 2, name: "Grouping suggestions" })).toBeInTheDocument();

    const callsBefore = vi.mocked(api.games).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Group" }));
    await waitFor(() => expect(api.groupGames).toHaveBeenCalledWith([4, 5]));
    await waitFor(() => expect(vi.mocked(api.games).mock.calls.length).toBeGreaterThan(callsBefore));
    // the modal closes once the suggestion is applied
    await waitFor(() =>
      expect(screen.queryByRole("heading", { level: 2, name: "Grouping suggestions" })).not.toBeInTheDocument(),
    );
  });

  it("shows no chip without suggestions", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);
    expect(screen.queryByRole("button", { name: /suggestions?/ })).not.toBeInTheDocument();
  });
});

describe("GamesPage infinite loading", () => {
  it("keeps pages 1-3 in order across a filter round-trip to a single-page filter", async () => {
    const requested: GamesQuery[] = [];
    vi.mocked(api.games).mockImplementation(async (q: GamesQuery) => {
      requested.push(q);
      if (q.completion === "completed") return gamesPage(q.page ?? 1, 2, "B", 1000);
      return gamesPage(q.page ?? 1, 49, "A", 1);
    });
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    renderGames([], client);

    await screen.findByRole("heading", { level: 3, name: "A 1" });
    await waitFor(() => expect(observers.some((o) => o.el.isConnected)).toBe(true));
    intersectSentinel();
    await screen.findByRole("heading", { level: 3, name: "A 25" });
    await waitFor(() => expect(vi.mocked(api.games)).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(observers.some((o) => o.el.isConnected)).toBe(true));
    intersectSentinel();
    await screen.findByRole("heading", { level: 3, name: "A 49" });
    await waitFor(() => expect(vi.mocked(api.games)).toHaveBeenCalledTimes(3));

    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(
      Array.from({ length: 49 }, (_, i) => `A ${i + 1}`),
    );
    // all three pages requested exactly once, the sentinel disconnected
    expect(requested.map((q) => q.page)).toEqual([1, 2, 3]);
    await waitFor(() => expect(observers.some((o) => o.el.isConnected)).toBe(false));

    // filter A (3 pages) -> filter B (1 page) -> back to A
    fireEvent.change(screen.getAllByRole("combobox")[0], { target: { value: "completed" } });
    await screen.findByRole("heading", { level: 3, name: "B 1" });
    expect(screen.queryByRole("heading", { level: 3, name: "A 1" })).not.toBeInTheDocument();

    fireEvent.change(screen.getAllByRole("combobox")[0], { target: { value: "" } });
    await screen.findByRole("heading", { level: 3, name: "A 1" });
    await waitFor(() => expect(client.isFetching()).toBe(0));

    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(
      Array.from({ length: 49 }, (_, i) => `A ${i + 1}`),
    );
    // never asks for page 4, and filter B never leaves its single page
    expect(requested.every((q) => (q.completion === "completed" ? q.page === 1 : (q.page ?? 1) <= 3))).toBe(true);
    expect(screen.queryByRole("heading", { level: 3, name: "B 1" })).not.toBeInTheDocument();
  });

  it("stops requesting pages once the last page is reached", async () => {
    vi.mocked(api.games).mockImplementation(async (q: GamesQuery) => gamesPage(q.page ?? 1, 26, "T", 1));
    renderGames();

    await screen.findByRole("heading", { level: 3, name: "T 1" });
    await waitFor(() => expect(observers.some((o) => o.el.isConnected)).toBe(true));
    intersectSentinel();
    await screen.findByRole("heading", { level: 3, name: "T 26" });
    await waitFor(() => expect(vi.mocked(api.games)).toHaveBeenCalledTimes(2));

    // total=26 fits in two pages: sentinel unmounts and its observer disconnects
    await waitFor(() => expect(observers.some((o) => o.el.isConnected)).toBe(false));
    intersectSentinel();
    await act(async () => {
      await Promise.resolve();
    });
    expect(vi.mocked(api.games)).toHaveBeenCalledTimes(2);
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(
      Array.from({ length: 26 }, (_, i) => `T ${i + 1}`),
    );
  });

  it("keeps the previous filter's games visible while the next filter's first page loads", async () => {
    // Executor form because the tsconfig lib predates Promise.withResolvers.
    let resolveCompleted!: (value: GamesResponse) => void;
    const completed = new Promise<GamesResponse>((resolve) => {
      resolveCompleted = resolve;
    });
    vi.mocked(api.games).mockImplementation((q: GamesQuery) => {
      if (q.completion === "completed") return completed;
      return Promise.resolve({ total: 2, page: 1, page_size: 24, games: [deckItem, lone] });
    });
    renderGames();

    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);
    fireEvent.change(screen.getAllByRole("combobox")[0], { target: { value: "completed" } });
    await waitFor(() =>
      expect(api.games).toHaveBeenCalledWith(expect.objectContaining({ completion: "completed", page: 1 })),
    );
    // old content stays rendered instead of blanking while the new page is in flight
    expect(screen.getByLabelText(`${platformLabel("gog")!} 80%`)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Long Game" })).toBeInTheDocument();

    resolveCompleted(gamesPage(1, 1, "Completed", 500));
    expect(await screen.findByRole("heading", { level: 3, name: "Completed 1" })).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole("heading", { level: 3, name: "Long Game" })).not.toBeInTheDocument(),
    );
  });
});

describe("GamesPage toolbar toggles", () => {
  it("shows the server's error message when loading the library fails", async () => {
    setup([], new ApiError(500, "Library unavailable"));

    expect(await screen.findByText("Library unavailable")).toBeInTheDocument();
    expect(screen.queryByText("No games match your filters.")).not.toBeInTheDocument();
  });

  it("clears the console filter when switching platform away from psn", async () => {
    vi.mocked(api.games).mockResolvedValue({ total: 2, page: 1, page_size: 24, games: [deckItem, lone] });
    renderGames([], undefined, "/?platform=psn&console=PS5");
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    // completion select [0], platform select [1]
    const platformSelect = screen.getAllByRole("combobox")[1];
    fireEvent.change(platformSelect, { target: { value: "steam" } });
    await waitFor(() => expect(currentSearch).not.toContain("console"));
    // Pre-existing react-router 7.18.7 quirk (issue #261): useSearchParams passes a
    // render-time snapshot to the functional updater, so the two synchronous writes
    // in the platform handler don't chain — the platform write is lost when the
    // console param is cleared in the same event. Identical pre-refactor (verified
    // against 254de5a). Update this assertion when #261 lands the atomic writer.
    expect(currentSearch).toBe("?platform=psn");
  });

  it("exposes the sort tabs as a named group with aria-pressed on each option", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    const group = screen.getByRole("group", { name: "Sort games" });
    const recent = within(group).getByRole("button", { name: "Recent" });
    const completion = within(group).getByRole("button", { name: "Completion" });
    expect(recent.getAttribute("aria-pressed")).toBe("true");
    expect(completion.getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(completion);
    expect(within(group).getByRole("button", { name: "Completion" }).getAttribute("aria-pressed")).toBe("true");
    expect(within(group).getByRole("button", { name: "Recent" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("exposes the List/Grid view toggle as a named group with aria-pressed", async () => {
    setup();
    await screen.findByLabelText(`${platformLabel("gog")!} 80%`);

    const group = screen.getByRole("group", { name: "View" });
    const list = within(group).getByRole("button", { name: "List view" });
    const grid = within(group).getByRole("button", { name: "Grid view" });
    // default view is grid
    expect(grid.getAttribute("aria-pressed")).toBe("true");
    expect(list.getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(list);
    await waitFor(() => expect(currentSearch).toBe("?view=list"));
    expect(within(group).getByRole("button", { name: "List view" }).getAttribute("aria-pressed")).toBe("true");
    expect(within(group).getByRole("button", { name: "Grid view" }).getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(grid);
    await waitFor(() => expect(currentSearch).toBe("?view=grid"));
    expect(within(group).getByRole("button", { name: "Grid view" }).getAttribute("aria-pressed")).toBe("true");
  });

  // Back-button restore: a saved scroll marker for the CURRENT filters makes
  // the page fetch pages until it has the saved item count - and stop early at
  // the last page instead of requesting forever.
  it("restores scroll by fetching pages up to the saved item count, then stops at the last page", async () => {
    const scrollTo = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    // jsdom has no rAF by default; run the restore callback synchronously.
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0);
      return 0;
    });
    // 3 pages (72 items at page_size 24), a saved count that needs page 3.
    vi.mocked(api.games).mockImplementation(async (q: GamesQuery) =>
      gamesPage(q.page ?? 1, 72, "R", 500),
    );
    sessionStorage.setItem(
      "pantheon.gamesScroll",
      JSON.stringify({ filterKey: "", scrollY: 1234, itemCount: 50 }),
    );
    try {
      renderGames([]);

      // the restore loop pulls page 2 and 3 without any sentinel activity
      await waitFor(() => expect(vi.mocked(api.games)).toHaveBeenCalledTimes(3));
      expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(72);
      expect(scrollTo).toHaveBeenCalledWith(0, 1234);
      // exactly pages 1..3, then the loop is satisfied and stops
      expect(vi.mocked(api.games).mock.calls.map((c) => c[0].page)).toEqual([1, 2, 3]);
    } finally {
      scrollTo.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it("gives up on the saved count once the library is out of pages (no unbounded fetches)", async () => {
    const scrollTo = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0);
      return 0;
    });
    // 2 pages (30 items), but the marker claims 99 - the loop must stop at
    // !hasNextPage, not keep requesting page 3+ (the backend echoes
    // out-of-range pages as empty, so a non-terminating loop is silent).
    vi.mocked(api.games).mockImplementation(async (q: GamesQuery) =>
      gamesPage(q.page ?? 1, 30, "R", 500),
    );
    sessionStorage.setItem(
      "pantheon.gamesScroll",
      JSON.stringify({ filterKey: "", scrollY: 777, itemCount: 99 }),
    );
    try {
      renderGames([]);

      await waitFor(() => expect(scrollTo).toHaveBeenCalledWith(0, 777));
      expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(30);
      expect(vi.mocked(api.games).mock.calls.map((c) => c[0].page)).toEqual([1, 2]);
      // and it stays terminated
      await act(async () => {
        await Promise.resolve();
      });
      expect(vi.mocked(api.games)).toHaveBeenCalledTimes(2);
    } finally {
      scrollTo.mockRestore();
      vi.unstubAllGlobals();
    }
  });
});
