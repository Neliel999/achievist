import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { Game, GameDeck } from "../../types";
import { platformLabel } from "../../lib/platforms";
import { GamesGrid } from "./GamesGrid";
import type { GamesGridProps } from "./GamesGrid";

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
  hltb_remaining: 3.5,
  canonical_game_id: 1,
  canonical_name: "Hades Deluxe Edition",
};
const steam: Game = {
  ...gog,
  platform_game_id: 1,
  platform: "steam",
  platform_app_id: "100",
  name: "Hades",
  completion_pct: 50,
  earned_achievements: 5,
};
const deck: GameDeck = {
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
const lone: Game = {
  ...gog,
  platform_game_id: 3,
  platform: "steam",
  name: "Long Game",
  canonical_game_id: null,
  canonical_name: null,
};
const flipTransition = { duration: 0 };

function baseProps(overrides: Partial<GamesGridProps> = {}): GamesGridProps {
  return {
    games: [],
    initialLoading: false,
    expandedDeck: null,
    selecting: false,
    showRemaining: false,
    flipTransition,
    isSelected: () => false,
    onExpandDeck: vi.fn(),
    onCollapseDeck: vi.fn(),
    onOpen: vi.fn(),
    onToggleSelect: vi.fn(),
    ...overrides,
  };
}

function gridUi(props: GamesGridProps) {
  return (
    <MemoryRouter>
      <GamesGrid {...props} />
    </MemoryRouter>
  );
}

describe("GamesGrid", () => {
  it("renders the grid skeleton branch while loading", () => {
    const { container } = render(gridUi(baseProps({ initialLoading: true })));

    const grid = container.querySelector(".grid.grid-cols-1");
    expect(grid?.children).toHaveLength(8);
    expect(screen.queryByRole("heading", { level: 3 })).not.toBeInTheDocument();
  });

  it("renders a deck card for a deck and a game card for a lone game, passing showRemaining through", () => {
    const props = baseProps({ games: [deck, lone], showRemaining: true });
    const { rerender } = render(gridUi(props));

    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
      "Hades Deluxe Edition",
      "Long Game",
    ]);
    // the deck front carries its per-platform strip; a plain GameCard does not
    expect(screen.getByLabelText(`${platformLabel("gog")!} 80%`)).toBeInTheDocument();
    expect(screen.getByLabelText(`${platformLabel("steam")!} 50%`)).toBeInTheDocument();
    expect(screen.getAllByText("~3.5h to 100%")).toHaveLength(2);

    rerender(gridUi(baseProps({ games: [deck, lone], showRemaining: false })));
    expect(screen.queryByText("~3.5h to 100%")).not.toBeInTheDocument();
  });
});
