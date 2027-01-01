import { Surface } from "../../components/ui";
import type { SharedGame } from "../../types";
import { SharedGameRow } from "./SharedGameRow";

export type SharedGamesGridProps = {
  games: SharedGame[];
  totalSharedGames: number;
  onCompare: (game: SharedGame) => void;
};

export function SharedGamesGrid({ games, totalSharedGames, onCompare }: SharedGamesGridProps) {
  if (games.length === 0) {
    return (
      <Surface className="p-6 text-center text-sm text-muted">
        {totalSharedGames === 0
          ? "No shared games yet — once two of you own the same game, it'll show up here."
          : "No shared games match your search/filter."}
      </Surface>
    );
  }
  return (
    <div className="grid gap-2.5 sm:grid-cols-2">
      {games.map((g) => (
        <SharedGameRow
          key={g.platform_game_id}
          game={g}
          onCompare={() => onCompare(g)}
        />
      ))}
    </div>
  );
}
