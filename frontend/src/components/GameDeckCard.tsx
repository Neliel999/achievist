import { Layers, X } from "lucide-react";
import type { Game, GameDeck } from "../types";
import { GameCard } from "./GameCard";

type DeckGame = Game & { deck: GameDeck };

const CHIP =
  "inline-flex items-center gap-1 rounded-md border border-line bg-ink-850/90 px-2 py-0.5 text-[11px] font-semibold text-slate-200 transition hover:bg-ink-700";

/**
 * A library item whose platform entries are grouped: the front card aggregates
 * the whole group and, once expanded, one card per platform fans out beneath
 * it. The front card keeps opening the representative entry's detail page —
 * expanding is the Expand chip's job, collapsing the Collapse chip's — so
 * none of the three actions can be mistaken for another. While the page is
 * selecting games to group, the front card selects (for all its members)
 * instead, and member cards stay plain.
 */
export function GameDeckCard({
  game,
  expanded,
  selecting = false,
  selected,
  showRemaining,
  onExpand,
  onCollapse,
  onOpen,
  onToggleSelect,
}: {
  game: DeckGame;
  expanded: boolean;
  selecting?: boolean;
  selected?: boolean;
  showRemaining?: boolean;
  onExpand: () => void;
  onCollapse: () => void;
  onOpen: (platformGameId: number) => void;
  onToggleSelect?: () => void;
}) {
  const deck = game.deck;
  const frontName = game.canonical_name ?? game.name;
  const front: Game = {
    ...game,
    name: frontName,
    sgdb_cover_url: game.sgdb_cover_url ?? deck.cover_url,
  };
  const frontCard = (
    <GameCard
      game={front}
      deck={deck}
      selected={selected}
      showRemaining={showRemaining}
      onClick={selecting ? onToggleSelect : () => onOpen(game.platform_game_id)}
    />
  );

  if (!expanded) {
    return (
      <div className="relative">
        {frontCard}
        {!selecting && (
          <button
            type="button"
            onClick={onExpand}
            aria-label={`Expand ${frontName}`}
            title="Show each platform's entry"
            className={`absolute right-2 top-2 z-20 ${CHIP}`}
          >
            <Layers size={12} />
            {deck.members.length} platforms
          </button>
        )}
      </div>
    );
  }

  return (
    <div>
      <div className="mb-1.5 flex justify-end">
        <button
          type="button"
          onClick={onCollapse}
          aria-label={`Collapse ${frontName}`}
          className={CHIP}
        >
          <X size={12} />
          Collapse
        </button>
      </div>
      <div className="space-y-1.5">
        {frontCard}
        {deck.members.map((m) => (
          <GameCard
            key={m.platform_game_id}
            // An entry without its own cover inherits the deck's.
            game={{ ...m, sgdb_cover_url: m.sgdb_cover_url ?? deck.cover_url }}
            onClick={() => onOpen(m.platform_game_id)}
          />
        ))}
      </div>
    </div>
  );
}
