import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { AchievementSearchResult, Game } from "../types";

const navigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => navigate };
});

const games = vi.fn();
const searchAchievements = vi.fn();
vi.mock("../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    games: (...a: unknown[]) => games(...a),
    searchAchievements: (...a: unknown[]) => searchAchievements(...a),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { ApiError } = await import("../api");
const { appQueryDefaults, createQueryWrapper } = await import("../lib/queryClient");
const { CommandPalette, hrefFor, toResults } = await import("./CommandPalette");

const GAME = {
  platform_game_id: 7,
  platform: "steam",
  name: "Hollow Knight",
  icon_url: null,
  sgdb_cover_url: null,
  completion_pct: 42.4,
} as unknown as Game;

const ACH = {
  platform_game_id: 9,
  platform_ach_id: "abc",
  platform: "xbox",
  name: "Hollow Victory",
  game_name: "Some Other Game",
  icon_url: null,
  rarity_pct: 1.2,
} as unknown as AchievementSearchResult;

function setup(client = new QueryClient({ defaultOptions: appQueryDefaults })) {
  games.mockResolvedValue({ games: [GAME] });
  searchAchievements.mockResolvedValue({ achievements: [ACH] });
  return render(
    <MemoryRouter>
      <CommandPalette />
    </MemoryRouter>,
    { wrapper: createQueryWrapper(client) },
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("CommandPalette", () => {
  it("spells the shortcut Ctrl, never with a command glyph", () => {
    setup();
    expect(screen.getByText("Ctrl K")).toBeTruthy();
    // This household is on Windows. A stray ⌘ anywhere in the palette is a bug.
    expect(document.body.textContent).not.toContain("⌘");
    expect(document.body.textContent).not.toContain("Cmd");
  });

  it("does not grab focus when the page loads", () => {
    // The focus-restore effect also runs on mount, where the palette is
    // already closed. Restoring unconditionally put focus on the trigger on
    // every page load, which pushed the first Tab past the skip link.
    setup();
    expect(document.activeElement).toBe(document.body);
  });

  it("returns focus to the trigger after it has been opened and closed", async () => {
    // Opened by clicking the trigger, so the trigger is the opener useModal
    // hands focus back to on close.
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole("button", { name: /search games and achievements/i }));
    await user.keyboard("{Escape}");
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: /search games and achievements/i }),
    );
  });

  it("opens on Ctrl+K and closes on Escape", async () => {
    const user = userEvent.setup();
    setup();
    expect(screen.queryByRole("dialog")).toBeNull();

    await user.keyboard("{Control>}k{/Control}");
    expect(screen.getByRole("dialog")).toBeTruthy();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("searches both games and achievements and lists them together", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole("button", { name: /search games and achievements/i }));
    await user.type(screen.getByRole("combobox"), "hollow");

    await waitFor(() => expect(screen.getByText("Hollow Knight")).toBeTruthy());
    expect(screen.getByText("Hollow Victory")).toBeTruthy();
    expect(games).toHaveBeenCalledWith(expect.objectContaining({ search: "hollow" }));
    expect(searchAchievements).toHaveBeenCalledWith(expect.objectContaining({ q: "hollow" }));
  });

  it("shows an explicit error when the search requests fail", async () => {
    const user = userEvent.setup();
    setup();
    games.mockRejectedValue(new ApiError(500, "Search unavailable"));
    searchAchievements.mockRejectedValue(new ApiError(500, "Search unavailable"));

    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox"), "hollow");

    expect(await screen.findByRole("alert")).toHaveTextContent("Search unavailable");
  });

  it("keeps cached results and warns when a same-term refetch fails", async () => {
    const user = userEvent.setup();
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    setup(client);

    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox"), "hollow");
    await waitFor(() => expect(screen.getByText("Hollow Knight")).toBeTruthy());

    games.mockRejectedValueOnce(new ApiError(500, "Search unavailable"));
    searchAchievements.mockRejectedValueOnce(new ApiError(500, "Search unavailable"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["command-search", "hollow"] });
    });

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Couldn't refresh — showing cached data.",
    );
    expect(screen.getByText("Hollow Knight")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not search on a single character", async () => {
    const user = userEvent.setup();
    setup();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox"), "h");
    await new Promise((r) => setTimeout(r, 350));
    expect(games).not.toHaveBeenCalled();
  });

  it("opens the highlighted result on Enter", async () => {
    const user = userEvent.setup();
    setup();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox"), "hollow");
    await waitFor(() => expect(screen.getByText("Hollow Knight")).toBeTruthy());

    await user.keyboard("{Enter}");
    expect(navigate).toHaveBeenCalledWith("/games/7");
  });

  it("arrow keys move down the combined list, into the achievements", async () => {
    const user = userEvent.setup();
    setup();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox"), "hollow");
    await waitFor(() => expect(screen.getByText("Hollow Victory")).toBeTruthy());

    await user.keyboard("{ArrowDown}{Enter}");
    // the achievement's own game, not the game result above it
    expect(navigate).toHaveBeenCalledWith("/games/9");
  });

  it("keeps Tab inside the dialog and never lands on an option", async () => {
    const user = userEvent.setup();
    setup();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(screen.getByRole("combobox"), "hollow");
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(2));

    const dialog = screen.getByRole("dialog");
    const seen = new Set<Element>();
    for (let i = 0; i < 5; i++) {
      await user.keyboard("{Tab}");
      const el = document.activeElement as Element;
      expect(dialog.contains(el)).toBe(true);
      seen.add(el);
    }
    // options are tabindex=-1: they are reached via arrow keys, not Tab
    expect(screen.getAllByRole("option").some((o) => seen.has(o))).toBe(false);
  });

  it("closes on Escape no matter which element inside the dialog has focus", async () => {
    const user = userEvent.setup();
    setup();
    await user.keyboard("{Control>}k{/Control}");
    // move focus off the input, onto the close button
    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /close search/i }));

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("wires the combobox to its listbox and tracks aria-activedescendant with the arrow keys", async () => {
    const user = userEvent.setup();
    setup();
    await user.keyboard("{Control>}k{/Control}");
    const input = screen.getByRole("combobox");
    await user.type(input, "hollow");
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(2));

    const listbox = screen.getByRole("listbox");
    const [first, second] = screen.getAllByRole("option");
    expect(input.getAttribute("aria-controls")).toBe(listbox.id);
    expect(input.getAttribute("aria-expanded")).toBe("true");
    expect(input.getAttribute("aria-activedescendant")).toBe(first.id);
    expect(first.getAttribute("aria-selected")).toBe("true");
    expect(first.tabIndex).toBe(-1);

    await user.keyboard("{ArrowDown}");
    expect(input.getAttribute("aria-activedescendant")).toBe(second.id);
    expect(second.getAttribute("aria-selected")).toBe("true");
    expect(first.getAttribute("aria-selected")).toBe("false");

    await user.keyboard("{ArrowUp}");
    expect(input.getAttribute("aria-activedescendant")).toBe(first.id);
  });
});

describe("toResults", () => {
  it("keys achievements by game as well as achievement id", () => {
    const same = { ...ACH, platform_ach_id: "complete" };
    const [a, b] = toResults(
      [],
      [
        { ...same, platform_game_id: 1 },
        { ...same, platform_game_id: 2 },
      ] as AchievementSearchResult[],
    );
    // Two games can both have a "complete" achievement; unkeyed by game they
    // would collide and React would drop one.
    expect(a.id).not.toEqual(b.id);
  });

  it("sends an achievement to the game it belongs to", () => {
    const [r] = toResults([], [ACH]);
    expect(hrefFor(r)).toBe("/games/9");
  });
});
