import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { GameCard } from "./GameCard.tsx";
import { GameDeckCard } from "./GameDeckCard.tsx";
import { fmtPlaytime } from "../../lib/format";
import { platformLabel } from "../../lib/platforms";
import type { Game, GameDeck } from "../../types";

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

function renderDeck(expanded: boolean, handlers?: Partial<Parameters<typeof GameDeckCard>[0]>) {
  // Member cards render as router Links now, so a router context is required.
  return render(
    <MemoryRouter>
      <GameDeckCard
        game={{ ...gog, deck }}
        expanded={expanded}
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onOpen={vi.fn()}
        {...handlers}
      />
    </MemoryRouter>,
  );
}

describe("GameCard on a deck front", () => {
  it("shows the summed playtime, the per-platform strip and the merged bar, not trophy counts", () => {
    render(<GameCard game={gog} deck={deck} />);

    expect(screen.getByText(fmtPlaytime(15)!)).toBeInTheDocument();
    expect(screen.getByLabelText(`${platformLabel("gog")!} 80%`)).toBeInTheDocument();
    expect(screen.getByLabelText(`${platformLabel("steam")!} 50%`)).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "50");
    expect(screen.queryByText("8 / 10")).not.toBeInTheDocument();
    // the merged numbers are explainable on hover
    expect(screen.getByRole("progressbar")).toHaveAttribute(
      "title",
      "1 of 2 achievements unlocked across all platforms",
    );
  });

  it("falls back to the entry's own numbers without a deck", () => {
    render(<GameCard game={gog} />);
    expect(screen.getByText("8 / 10")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "80");
  });
});

describe("GameDeckCard", () => {
  it("expands when the front card is clicked, and collapses on a second click", () => {
    const onExpand = vi.fn();
    const onCollapse = vi.fn();
    const onOpen = vi.fn();
    const { rerender } = render(
      <MemoryRouter>
        <GameDeckCard
          game={{ ...gog, deck }}
          expanded={false}
          onExpand={onExpand}
          onCollapse={onCollapse}
          onOpen={onOpen}
        />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getAllByRole("heading", { level: 3, name: "Hades Deluxe Edition" })[0]);
    expect(onExpand).toHaveBeenCalledTimes(1);
    expect(onOpen).not.toHaveBeenCalled();

    rerender(
      <MemoryRouter>
        <GameDeckCard
          game={{ ...gog, deck }}
          expanded
          onExpand={onExpand}
          onCollapse={onCollapse}
          onOpen={onOpen}
        />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getAllByRole("heading", { level: 3, name: "Hades Deluxe Edition" })[0]);
    expect(onCollapse).toHaveBeenCalledTimes(1);
    expect(onExpand).toHaveBeenCalledTimes(1);
  });

  it("renders a stack of offset layers behind the collapsed front card, none when expanded", () => {
    const { container, rerender } = renderDeck(false);
    // two members -> one layer, offset down-right like the reference stack
    const layers = container.querySelectorAll("div[aria-hidden]");
    expect(layers).toHaveLength(1);
    expect(layers[0]).toHaveStyle({ transform: "translate(6px, 6px)" });

    rerender(
      <MemoryRouter>
        <GameDeckCard
          game={{ ...gog, deck }}
          expanded
          onExpand={vi.fn()}
          onCollapse={vi.fn()}
          onOpen={vi.fn()}
        />
      </MemoryRouter>,
    );
    expect(container.querySelectorAll("div[aria-hidden]")).toHaveLength(0);
  });

  it("fans out one clickable card per platform when expanded, and dims the front card", () => {
    const onOpen = vi.fn();
    const { container } = renderDeck(true, { onOpen });

    // the front card keeps its canonical name, the member card its own;
    // member cards are real links to their game pages now
    const memberLink = container.querySelector('a[href="/games/1"]');
    expect(memberLink).not.toBeNull();
    fireEvent.click(memberLink!);
    expect(onOpen).toHaveBeenCalledTimes(1);
    // every member card shows a cover: the one without its own inherits the deck's
    const covers = Array.from(container.querySelectorAll("img"));
    expect(covers).toHaveLength(3);
    expect(covers.every((img) => img.getAttribute("src") === "https://cdn/steam.png")).toBe(true);
    // the front card is dimmed while expanded
    expect(screen.getAllByRole("heading", { level: 3, name: "Hades Deluxe Edition" })[0].closest("div.opacity-40")).not.toBeNull();
  });

  it("shows the deck total on the front card and each member's own remaining on its fan card", () => {
    const deckWithHltb: GameDeck = {
      ...deck,
      members: [
        { ...gog, hltb_remaining: 20 },
        { ...steam, hltb_remaining: 50 },
      ],
    };
    renderDeck(true, {
      showRemaining: true,
      game: { ...gog, deck: deckWithHltb, hltb_remaining: 70 },
    });

    // front card: the deck-wide total; fan members: their own estimates
    expect(screen.getByText("~70h to 100%")).toBeInTheDocument();
    expect(screen.getByText("~20h to 100%")).toBeInTheDocument();
    expect(screen.getByText("~50h to 100%")).toBeInTheDocument();
  });

  it("hides the remaining time on member cards when the sort is not 'fastest'", () => {
    const deckWithHltb: GameDeck = {
      ...deck,
      members: [
        { ...gog, hltb_remaining: 20 },
        { ...steam, hltb_remaining: 50 },
      ],
    };
    renderDeck(true, { game: { ...gog, deck: deckWithHltb, hltb_remaining: 70 } });

    expect(screen.queryByText("~70h to 100%")).not.toBeInTheDocument();
    expect(screen.queryByText("~20h to 100%")).not.toBeInTheDocument();
  });

  it("keeps fan members mounted through an exit animation on collapse instead of snapping away", async () => {
    const { container, rerender } = renderDeck(true);
    expect(container.querySelector('a[href="/games/1"]')).not.toBeNull();

    rerender(
      <MemoryRouter>
        <GameDeckCard
          game={{ ...gog, deck }}
          expanded={false}
          onExpand={vi.fn()}
          onCollapse={vi.fn()}
          onOpen={vi.fn()}
        />
      </MemoryRouter>,
    );
    // AnimatePresence exit in flight: the member card is still in the DOM…
    expect(container.querySelector('a[href="/games/1"]')).not.toBeNull();
    // …and unmounts once the exit completes.
    await waitFor(() => expect(container.querySelector('a[href="/games/1"]')).toBeNull(), { timeout: 3000 });
  });
});
