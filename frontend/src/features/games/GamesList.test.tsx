import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { Game, GameDeck } from "../../types";
import { GamesList } from "./GamesList";
import type { GamesListProps } from "./GamesList";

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
const steam: Game = {
  ...gog,
  platform_game_id: 1,
  platform: "steam",
  platform_app_id: "100",
  name: "Hades",
  sgdb_cover_url: "https://cdn/steam.png",
  completion_pct: 50,
  earned_achievements: 5,
};
const deck: GameDeck = {
  type: "deck",
  canonical_game_id: 1,
  name: "Hades Collection",
  icon_url: null,
  sgdb_cover_url: null,
  cover_url: "https://example.test/deck.png",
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

function baseProps(overrides: Partial<GamesListProps> = {}): GamesListProps {
  return {
    games: [],
    initialLoading: false,
    selecting: false,
    showRemaining: false,
    flipTransition: { duration: 0 },
    isSelected: () => false,
    onOpen: vi.fn(),
    onToggleSelect: vi.fn(),
    ...overrides,
  };
}

describe("GamesList", () => {
  it("builds a deck row from the deck name and its first member, with the deck cover fallback", () => {
    const { container } = render(
      <MemoryRouter>
        <GamesList {...baseProps({ games: [deck, lone] })} />
      </MemoryRouter>,
    );

    expect(screen.getByText("Hades Collection")).toBeInTheDocument();
    expect(screen.getByText("Long Game")).toBeInTheDocument();
    // the deck row's cover falls back to the deck's cover when the first member has none
    expect(container.querySelector("img")).toHaveAttribute("src", "https://example.test/deck.png");
    expect(screen.queryByText("Hades")).not.toBeInTheDocument();
  });
});
