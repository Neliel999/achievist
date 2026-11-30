import { Layers, X } from "lucide-react";
import type { Game, GameDeck } from "../types";
import { GameCard } from "./GameCard";

type DeckGame = Game & { deck: GameDeck };

const CHIP =
  "inline-flex items-center gap-1 rounded-md border border-line bg-ink-850/90 px-2 py-0.5 text-[11px] font-semibold text-slate-200 transition hover:bg-ink-700";

// How far each stack layer is offset down-right, in px.
const STACK_STEP = 6;

/**
 * A library item whose platform entries are grouped: the front card aggregates
 * the whole group and, once expanded, one card per platform fans out beneath
 * it. Clicking the front card expands the deck — the user picks which platform
 * to open from the fanned-out cards — and collapsing is the chip's job, in
 * the same corner either way. Collapsed, the card renders as a small stack of
 * offset layers (one per extra entry, capped) so the grouping is visible at
 * a glance. While the page is selecting games to group, the front card
 * selects (for all its members) instead and member cards stay plain.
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
      onClick={selecting ? onToggleSelect : onExpand}
    />
  );
  const layers = expanded ? 0 : Math.min(deck.members.length - 1, 3);

  return (
    <div
      className="relative"
      style={
        layers
          ? { marginRight: layers * STACK_STEP, marginBottom: layers * STACK_STEP }
          : undefined
      }
    >
      {Array.from({ length: layers }, (_, i) => (
        <div
          key={i}
          aria-hidden
          className="absolute inset-0 rounded-card border border-line bg-ink-800"
          style={{ transform: `translate(${(i + 1) * STACK_STEP}px, ${(i + 1) * STACK_STEP}px)` }}
        />
      ))}
      <div className="relative">
        {frontCard}
        {!selecting && (
          <button
            type="button"
            onClick={expanded ? onCollapse : onExpand}
            aria-label={`${expanded ? "Collapse" : "Expand"} ${frontName}`}
            title={expanded ? "Back to the whole library" : "Show each platform's entry"}
            className={`absolute right-2 top-2 z-20 ${CHIP}`}
          >
            {expanded ? <X size={12} /> : <Layers size={12} />}
            {expanded ? "Collapse" : `${deck.members.length} platforms`}
          </button>
        )}
      </div>
      {expanded && (
        <div className="mt-1.5 space-y-1.5">
          {deck.members.map((m) => (
            <GameCard
              key={m.platform_game_id}
              // An entry without its own cover inherits the deck's.
              game={{ ...m, sgdb_cover_url: m.sgdb_cover_url ?? deck.cover_url }}
              onClick={() => onOpen(m.platform_game_id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
