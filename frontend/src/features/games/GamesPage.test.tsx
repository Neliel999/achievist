import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Game, GameDeck, GroupingSuggestion } from "../../types";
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
const { createQueryWrapper } = await import("../../lib/queryClient");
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

function setup(suggestions: GroupingSuggestion[] = [], gamesError?: Error) {
  vi.mocked(api.accounts).mockResolvedValue([{ id: 1, platform: "steam" }] as never);
  if (gamesError) vi.mocked(api.games).mockRejectedValue(gamesError);
  else vi.mocked(api.games).mockResolvedValue({ total: 2, page: 1, page_size: 24, games: [deckItem, lone] });
  vi.mocked(api.psnConsoles).mockResolvedValue({ consoles: [] });
  vi.mocked(api.groupGames).mockResolvedValue({ canonical_game_id: 9 });
  vi.mocked(api.ungroupGames).mockResolvedValue({ ungrouped: 1 });
  vi.mocked(api.groupingSuggestions).mockResolvedValue({ suggestions });
  vi.mocked(api.dismissGroupingSuggestion).mockResolvedValue({ dismissed: 1 });
  const QueryWrapper = createQueryWrapper();
  return render(
    <QueryWrapper>
      <MemoryRouter>
        <ToastProvider>
          <SearchProbe />
          <GamesPage summary={null} />
        </ToastProvider>
      </MemoryRouter>
    </QueryWrapper>,
  );
}

const frontCard = () => screen.getAllByRole("heading", { level: 3, name: "Hades Deluxe Edition" })[0];

// The view mode is persisted to localStorage; clear it so one test's toggle
// can't leak into the next test's initial render.
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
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

describe("GamesPage toolbar toggles", () => {
  it("shows the server's error message when loading the library fails", async () => {
    setup([], new ApiError(500, "Library unavailable"));

    expect(await screen.findByText("Library unavailable")).toBeInTheDocument();
    expect(screen.queryByText("No games match your filters.")).not.toBeInTheDocument();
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
    expect(within(group).getByRole("button", { name: "List view" }).getAttribute("aria-pressed")).toBe("true");
    expect(within(group).getByRole("button", { name: "Grid view" }).getAttribute("aria-pressed")).toBe("false");
  });
});
