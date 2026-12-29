import { LayoutGroup, motion } from "motion/react";
import type { Transition } from "motion/react";
import type { Game, LibraryItem } from "../../types";
import { GameRow } from "./GameRow";
import { GameRowSkeleton } from "../../components/Skeleton";
import { itemKey } from "./libraryItems";

export type GamesListProps = {
  games: LibraryItem[];
  initialLoading: boolean;
  selecting: boolean;
  showRemaining: boolean;
  flipTransition: Transition;
  isSelected: (item: LibraryItem) => boolean;
  onOpen: () => void;
  onToggleSelect: (item: LibraryItem) => void;
};

export function GamesList({
  games,
  initialLoading,
  selecting,
  showRemaining,
  flipTransition,
  isSelected,
  onOpen,
  onToggleSelect,
}: GamesListProps) {
  if (initialLoading) {
    return (
      <div className="flex flex-col gap-1.5">
        {Array.from({ length: 8 }).map((_, i) => (
          <GameRowSkeleton key={i} />
        ))}
      </div>
    );
  }

  return (
    <LayoutGroup>
      <div className="flex flex-col gap-1.5">
        {games.map((item) => {
          // list view shows one row per entry; a deck stands for its best member
          const row: Game =
            item.type === "deck"
              ? { ...item.members[0], name: item.name, sgdb_cover_url: item.members[0].sgdb_cover_url ?? item.cover_url }
              : item;
          return (
            <motion.div key={itemKey(item)} layout transition={flipTransition}>
              <GameRow
                game={row}
                showRemaining={showRemaining}
                selected={selecting ? isSelected(item) : undefined}
                to={selecting ? undefined : `/games/${row.platform_game_id}`}
                onClick={selecting ? () => onToggleSelect(item) : onOpen}
              />
            </motion.div>
          );
        })}
      </div>
    </LayoutGroup>
  );
}
