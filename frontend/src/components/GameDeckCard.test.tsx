import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GameCard } from "./GameCard";
import { GameDeckCard } from "./GameDeckCard";
import { fmtPlaytime } from "../lib/format";
import { platformLabel } from "../lib/platforms";
import type { Game, GameDeck } from "../types";

const gog: Game = {
  platform_game_id: 2,
  platform: "gog",
  platform_app_id: "200",
  name: "Hades Deluxe Edition",
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  guide_url: null,
  igdb_cover_url: null,
  playtime_minutes: 5,
  earned_achievements: 8,
  total_achievements: 10,
  completion_pct: 80,
  last_played_at: null,
  hltb_remaining: null,
  canonical_game_id: 1,
  canonical_name: "Hades Deluxe Edition",
  deck: null,
};
const steam: Game = {
  ...gog,
  platform_game_id: 1,
  platform: "steam",
  platform_app_id: "100",
  name: "Hades",
  sgdb_cover_url: "https://cdn/steam.png",
  playtime_minutes: 10,
  earned_achievements: 5,
  completion_pct: 50,
};
const deck: GameDeck = {
  playtime_minutes: 15,
  cover_url: "https://cdn/steam.png",
  progress: { earned: 1, total: 2, pct: 50 },
  members: [gog, steam],
};

describe("GameCard on a deck front", () => {
  it("shows the summed playtime, the per-platform strip and the merged bar, not trophy counts", () => {
    render(<GameCard game={gog} deck={deck} />);

    expect(screen.getByText(fmtPlaytime(15)!)).toBeInTheDocument();
    expect(screen.getByLabelText(`${platformLabel("gog")!} 80%`)).toBeInTheDocument();
    expect(screen.getByLabelText(`${platformLabel("steam")!} 50%`)).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "50");
    expect(screen.queryByText("8 / 10")).not.toBeInTheDocument();
  });

  it("falls back to the entry's own numbers without a deck", () => {
    render(<GameCard game={gog} />);
    expect(screen.getByText("8 / 10")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "80");
  });
});

describe("GameDeckCard", () => {
  it("expands when the front card is clicked, without opening a member", () => {
    const onExpand = vi.fn();
    const onOpen = vi.fn();
    render(
      <GameDeckCard
        game={{ ...gog, deck }}
        expanded={false}
        onExpand={onExpand}
        onCollapse={vi.fn()}
        onOpen={onOpen}
      />,
    );

    fireEvent.click(screen.getByRole("heading", { level: 3, name: "Hades Deluxe Edition" }));
    expect(onExpand).toHaveBeenCalledTimes(1);
    expect(onOpen).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Collapse/ })).not.toBeInTheDocument();
  });

  it("renders a stack of offset layers behind the collapsed front card", () => {
    const { container } = render(
      <GameDeckCard
        game={{ ...gog, deck }}
        expanded={false}
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onOpen={vi.fn()}
      />,
    );

    // two members -> one layer, offset down-right like the reference stack
    const layers = container.querySelectorAll("div[aria-hidden]");
    expect(layers).toHaveLength(1);
    expect(layers[0]).toHaveStyle({ transform: "translate(6px, 6px)" });
  });

  it("fans out one clickable card per platform under the front card when expanded", () => {
    const onOpen = vi.fn();
    const { container } = render(
      <GameDeckCard
        game={{ ...gog, deck }}
        expanded
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onOpen={onOpen}
      />,
    );

    expect(screen.getByRole("button", { name: "Collapse Hades Deluxe Edition" })).toBeInTheDocument();
    // the front card keeps its canonical name, the member card its own
    fireEvent.click(screen.getByRole("heading", { level: 3, name: "Hades" }));
    expect(onOpen).toHaveBeenCalledWith(1);
    // every member card shows a cover: the one without its own inherits the deck's
    const covers = Array.from(container.querySelectorAll("img"));
    expect(covers).toHaveLength(3);
    expect(covers.every((img) => img.getAttribute("src") === "https://cdn/steam.png")).toBe(true);
  });
});
