import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { GameDetail } from "../../types";
import { GameDetailStats } from "./GameDetailStats";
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
  playtime_minutes: 750,
  earned_achievements: 17,
  total_achievements: 42,
  completion_pct: 40.4,
  last_played_at: "2026-02-01T12:00:00Z",
  hltb_main: 12,
  hltb_extra: 20,
  hltb_complete: 30,
  rarity_summary: [],
  total_points: 1234,
  portrait_cover_url: null,
  ...over,
});

function setup({
  detail = game(),
  pct = Math.round(detail.completion_pct),
  hltbParts = [] as HltbPart[],
}: {
  detail?: GameDetail;
  pct?: number;
  hltbParts?: HltbPart[];
} = {}) {
  render(<GameDetailStats game={detail} pct={pct} hltbParts={hltbParts} />);
}

describe("GameDetailStats", () => {
  it("shows playtime, completion, time-to-beat, points and last played", () => {
    setup({
      hltbParts: [
        ["Main", "12h"],
        ["Main + Extra", "20h"],
        ["Completionist", "30h"],
      ],
    });

    expect(screen.getByText("Playtime")).toBeInTheDocument();
    expect(screen.getByText("12h 30m")).toBeInTheDocument();
    expect(screen.getByText("Completion")).toBeInTheDocument();
    expect(screen.getByText("17/42")).toBeInTheDocument();
    expect(screen.getByText("40%")).toBeInTheDocument();
    expect(screen.getAllByText("Time to beat")).toHaveLength(1);
    expect(screen.getByText("12h")).toBeInTheDocument();
    // The hero only shows the first HLTB part; the sidebar lists the rest.
    expect(screen.queryByText("20h")).toBeNull();
    expect(screen.queryByText("30h")).toBeNull();
    expect(screen.getByText("Points")).toBeInTheDocument();
    expect(screen.getByText("1,234")).toBeInTheDocument();
    expect(screen.getByText("Last played")).toBeInTheDocument();
    expect(screen.getByText(/Feb 2026/)).toBeInTheDocument();
  });

  it("omits tiles whose data is missing but keeps the completion tile", () => {
    setup({
      detail: game({
        playtime_minutes: null,
        total_points: 0,
        last_played_at: null,
      }),
      pct: 0,
      hltbParts: [],
    });

    expect(screen.getByText("Completion")).toBeInTheDocument();
    expect(screen.getByText("17/42")).toBeInTheDocument();
    expect(screen.queryByText("Playtime")).toBeNull();
    expect(screen.queryByText("Time to beat")).toBeNull();
    expect(screen.queryByText("Points")).toBeNull();
    expect(screen.queryByText("Last played")).toBeNull();
  });
});
