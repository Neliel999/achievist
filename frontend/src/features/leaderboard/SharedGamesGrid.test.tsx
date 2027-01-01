import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SharedGame } from "../../types";
import { SharedGamesGrid } from "./SharedGamesGrid";

const game = (over: Partial<SharedGame> = {}): SharedGame => ({
  icon_url: null,
  last_activity: null,
  name: "Hades",
  platform: "steam",
  platform_game_id: 7,
  players: [
    {
      avatar_url: null,
      completion_pct: 80,
      display_name: "Alice",
      earned: 8,
      last_played_at: null,
      total: 10,
      user_id: 1,
      username: "alice",
    },
  ],
  sgdb_cover_url: null,
  ...over,
});

describe("SharedGamesGrid", () => {
  it("shows the no-shared-games copy when the family has no shared games at all", () => {
    render(<SharedGamesGrid games={[]} totalSharedGames={0} onCompare={vi.fn()} />);

    expect(
      screen.getByText("No shared games yet — once two of you own the same game, it'll show up here."),
    ).toBeInTheDocument();
  });

  it("shows the filtered-empty copy when shared games exist but none match", () => {
    render(<SharedGamesGrid games={[]} totalSharedGames={3} onCompare={vi.fn()} />);

    expect(screen.getByText("No shared games match your search/filter.")).toBeInTheDocument();
  });

  it("renders a card per game and passes the clicked game to onCompare", () => {
    const onCompare = vi.fn();
    render(
      <SharedGamesGrid
        games={[game({ platform_game_id: 7, name: "Hades" }), game({ platform_game_id: 8, name: "Celeste" })]}
        totalSharedGames={2}
        onCompare={onCompare}
      />,
    );

    expect(screen.getByText("Hades")).toBeInTheDocument();
    expect(screen.getByText("Celeste")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Celeste").closest("button") as HTMLButtonElement);
    expect(onCompare).toHaveBeenCalledWith(expect.objectContaining({ platform_game_id: 8, name: "Celeste" }));
  });
});
