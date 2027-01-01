import { LayoutGroup, motion } from "motion/react";
import type { Transition } from "motion/react";
import type { LibraryItem } from "../../types";
import { GameCard } from "./GameCard";
import { GameDeckCard } from "./GameDeckCard";
import { GameCardSkeleton } from "../../components/Skeleton";
import { itemKey } from "./libraryItems";

export type GamesGridProps = {
  games: LibraryItem[];
  initialLoading: boolean;
  expandedDeck: number | null;
  selecting: boolean;
  showRemaining: boolean;
  flipTransition: Transition;
  isSelected: (item: LibraryItem) => boolean;
  onExpandDeck: (canonicalId: number) => void;
  onCollapseDeck: () => void;
  onOpen: () => void;
  onToggleSelect: (item: LibraryItem) => void;
};

export function GamesGrid({
  games,
  initialLoading,
  expandedDeck,
  selecting,
  showRemaining,
  flipTransition,
  isSelected,
  onExpandDeck,
  onCollapseDeck,
  onOpen,
  onToggleSelect,
}: GamesGridProps) {
  if (initialLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {Array.from({ length: 8 }).map((_, i) => (
          <GameCardSkeleton key={i} />
        ))}
      </div>
    );
  }

  return (
    <LayoutGroup>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {games.map((item) => {
          const isExpanded = item.type === "deck" && item.canonical_game_id === expandedDeck;
          const card =
            item.type === "deck" ? (
              <GameDeckCard
                deck={item}
                expanded={isExpanded}
                selecting={selecting}
                selected={selecting ? isSelected(item) : undefined}
                showRemaining={showRemaining}
                onExpand={() => onExpandDeck(item.canonical_game_id)}
                onCollapse={onCollapseDeck}
                onOpen={onOpen}
                onToggleSelect={() => onToggleSelect(item)}
              />
            ) : (
              <GameCard
                game={item}
                showRemaining={showRemaining}
                selected={selecting ? isSelected(item) : undefined}
                to={selecting ? undefined : `/games/${item.platform_game_id}`}
                onClick={selecting ? () => onToggleSelect(item) : onOpen}
              />
            );
          const key = itemKey(item);
          // While a deck is expanded only that game is shown; the others keep
          // their grid slots so the expanded deck stays exactly where it was.
          // motion wrappers with layout: sort changes FLIP-reorder the cards.
          return expandedDeck !== null && !isExpanded ? (
            <motion.div key={key} layout transition={flipTransition} className="invisible">
              {card}
            </motion.div>
          ) : (
            <motion.div
              key={key}
              layout
              transition={flipTransition}
              data-deck-expanded={isExpanded ? "true" : undefined}
            >
              {card}
            </motion.div>
          );
        })}
      </div>
    </LayoutGroup>
  );
}
