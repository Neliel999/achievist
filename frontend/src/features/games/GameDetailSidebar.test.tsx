import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { GameDetail } from "../../types";
import { GameDetailSidebar } from "./GameDetailSidebar";
import type { HltbPart } from "./gameDetailViewModel";

const game = (over: Partial<GameDetail> = {}): GameDetail => ({
  platform_game_id: 7,
  linked_account_id: 1,
  platform: "steam",
  platform_app_id: "app-7",
  name: "Some Game",
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  guide_url: null,
  igdb_cover_url: null,
  playtime_minutes: null,
  earned_achievements: 0,
  total_achievements: 0,
  completion_pct: 0,
  last_played_at: null,
  hltb_main: null,
  hltb_extra: null,
  hltb_complete: null,
  rarity_summary: [],
  total_points: 0,
  portrait_cover_url: null,
  ...over,
});

describe("GameDetailSidebar", () => {
  it("lists all time-to-beat parts only when there is more than one", () => {
    const parts: HltbPart[] = [
      ["Main", "12h"],
      ["Main + Extra", "20h"],
      ["Completionist", "30h"],
    ];
    const { rerender } = render(<GameDetailSidebar game={game()} hltbParts={parts} />);

    expect(screen.getByText("Time to beat")).toBeInTheDocument();
    expect(screen.getByText("Main + Extra")).toBeInTheDocument();
    expect(screen.getByText("20h")).toBeInTheDocument();
    expect(screen.getByText("Completionist")).toBeInTheDocument();
    expect(screen.getByText("30h")).toBeInTheDocument();

    rerender(<GameDetailSidebar game={game()} hltbParts={[["Main", "12h"]]} />);
    expect(screen.queryByText("Time to beat")).toBeNull();
  });

  it("renders the rarity breakdown bar and legend when tiers are present", () => {
    render(
      <GameDetailSidebar
        game={game({
          rarity_summary: [
            { tier: "Legendary", cnt: 1 },
            { tier: "Epic", cnt: 3 },
            { tier: "Common", cnt: 18 },
          ],
        })}
        hltbParts={[]}
      />,
    );

    expect(screen.getByText("Rarity breakdown")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Rarity breakdown — Legendary: 1, Epic: 3, Common: 18" })).toBeInTheDocument();
    expect(screen.getByText("Legendary")).toBeInTheDocument();
    expect(screen.getByText("Epic")).toBeInTheDocument();
    expect(screen.getByText("Common")).toBeInTheDocument();
  });

  it("omits the rarity card when there is no rarity summary", () => {
    render(<GameDetailSidebar game={game({ rarity_summary: [] })} hltbParts={[]} />);
    expect(screen.queryByText("Rarity breakdown")).toBeNull();
  });
});
