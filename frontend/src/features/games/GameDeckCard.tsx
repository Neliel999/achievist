import { useLayoutEffect, useRef, useState } from "react";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import type { Game, GameDeck } from "../../types";
import { GameCard } from "./GameCard.tsx";
import { Surface } from "../../components/ui";
import { SPRING_CARD, STAGGER, useMotionReduced, usePageTransition } from "../../lib/motion";

type DeckGame = Game & { deck: GameDeck };

// How far each stack layer is offset down-right, in px.
const STACK_STEP = 6;

type Placement = "right" | "left" | "down" | "up" | "bottom-right" | "bottom-left";

const PLACEMENT_CLS: Record<Placement, string> = {
  right: "left-full top-0 ml-2",
  left: "right-full top-0 mr-2",
  down: "left-0 top-full mt-2",
  up: "bottom-full left-0 mb-2",
  "bottom-right": "right-0 top-full mt-2",
  "bottom-left": "left-0 top-full mt-2",
};

// Unit vector pointing from a fan slot back toward the front card, per
// placement — members start at the card (offset along this vector) and spring
// out to their slot, so the fan reads as dealt from the deck. On collapse the
// same offset is the exit target, so cards fly back into the stack.
const PLACEMENT_DIR: Record<Placement, [number, number]> = {
  right: [-1, 0],
  left: [1, 0],
  down: [0, -1],
  up: [0, 1],
  "bottom-right": [-0.7, -0.7],
  "bottom-left": [0.7, -0.7],
};

// How far (px) a fan member travels from the front card's position.
const FAN_TRAVEL = 28;

/**
 * Where the fanned-out member cards go, given the deck's position on screen:
 * to the side the card is not on (right for a left-column card, left for a
 * right-column one), falling back to the other side, then below, above, and
 * finally the bottom corner on the card's own side.
 */
function choosePlacement(rect: DOMRect, count: number, vw: number, vh: number): Placement {
  const fanW = Math.min(count, 3) * 200 + 8;
  const fanH = count * 140;
  const rightHalf = rect.left >= vw / 2;
  const fits = {
    right: vw - rect.right >= fanW,
    left: rect.left >= fanW,
    down: vh - rect.bottom >= fanH,
    up: rect.top >= fanH,
  };
  const preferred: Placement = rightHalf ? "left" : "right";
  const other: Placement = rightHalf ? "right" : "left";
  if (fits[preferred]) return preferred;
  if (fits[other]) return other;
  if (fits.down) return "down";
  if (fits.up) return "up";
  return rightHalf ? "bottom-left" : "bottom-right";
}

/**
 * A library item whose platform entries are grouped. The front card aggregates
 * the whole group; clicking it expands the deck — the member cards fan out to
 * the side with room — and clicking it again collapses. While expanded the
 * front card dims so the focus is on the per-platform cards, each of which
 * opens its own detail page. Collapsed, the card renders as a small stack of
 * offset layers (one per extra entry, capped) so the grouping is visible at a
 * glance. While the page is selecting games to group, the front card selects
 * (for all its members) instead.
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
  onOpen: () => void;
  onToggleSelect?: () => void;
}) {
  const deck = game.deck;
  const frontName = game.canonical_name ?? game.name;
  const front: Game = {
    ...game,
    name: frontName,
    sgdb_cover_url: game.sgdb_cover_url ?? deck.cover_url,
  };
  const wrapperRef = useRef<HTMLDivElement>(null);
  const [placement, setPlacement] = useState<Placement>("down");
  const fanTransition = usePageTransition();
  const reduced = useMotionReduced();
  useLayoutEffect(() => {
    if (!expanded || !wrapperRef.current) return;
    const measure = () => {
      const r = wrapperRef.current!.getBoundingClientRect();
      setPlacement(choosePlacement(r, deck.members.length, window.innerWidth, window.innerHeight));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [expanded, deck.members.length]);

  const frontCard = (
    <GameCard
      game={front}
      deck={deck}
      selected={selected}
      showRemaining={showRemaining}
      onClick={selecting ? onToggleSelect : expanded ? onCollapse : onExpand}
      // The front card's art NEVER holds a layoutId (plain <img>): motion only
      // frees a layoutId on unmount, and the front card stays mounted while
      // expanded, so a front-held id would collide with the front member's
      // fan card (two connected holders = the clumsy cross-morph) and would
      // re-register mid-exit on collapse, hanging the fan's exit. Fan members
      // use namespaced "deck-art-<id>" ids, so they never collide with the
      // grid/list → detail "game-art-" ids either.
      artLayoutId={null}
    />
  );
  const layers = expanded ? 0 : Math.min(deck.members.length - 1, 3);

  return (
    <LayoutGroup id={`deck-${game.canonical_game_id}`}>
      <motion.div
        ref={wrapperRef}
        layout
        className="relative"
        style={
          layers
            ? { marginRight: layers * STACK_STEP, marginBottom: layers * STACK_STEP }
            : undefined
        }
      >
        {Array.from({ length: layers }, (_, i) => (
          <Surface
            key={i}
            variant="raised"
            aria-hidden
            className="absolute inset-0"
            style={{ transform: `translate(${(i + 1) * STACK_STEP}px, ${(i + 1) * STACK_STEP}px)` }}
          />
        ))}
        {/* dimmed while expanded: the member cards are the focus then */}
        <div
          className={`relative transition-opacity duration-200 ${expanded && !selecting ? "opacity-40 saturate-50" : ""}`}
        >
          {frontCard}
        </div>
        {/* AnimatePresence keeps fan members mounted through their exit
            animation on collapse, instead of snapping them out of existence */}
        <AnimatePresence>
          {expanded && (
            <motion.div
              key="fan"
              layout
              className={`absolute z-30 w-full space-y-1.5 ${PLACEMENT_CLS[placement]}`}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              // no exit on the container: a container-level opacity fade
              // (0.2s) would hide the members' longer (~0.4s) spring-back.
              // The members' own exit props carry the de-spawn, and
              // AnimatePresence still defers the unmount until they finish.
              transition={fanTransition}
            >
              {deck.members.map((m, i) => {
                // entrance starts at the front card, exit ends there — the
                // collapse mirrors the entrance
                const [dx, dy] = PLACEMENT_DIR[placement];
                return (
                <motion.div
                  key={m.platform_game_id}
                  layout
                  initial={{ opacity: 0, x: dx * FAN_TRAVEL, y: dy * FAN_TRAVEL, scale: 0.85 }}
                  animate={{ opacity: 1, x: 0, y: 0, scale: 1 }}
                  exit={{ opacity: 0, x: dx * FAN_TRAVEL, y: dy * FAN_TRAVEL, scale: 0.85 }}
                  transition={
                    reduced
                      ? { duration: 0, delay: 0 }
                      : { ...SPRING_CARD, delay: i * STAGGER }
                  }
                >
                  <GameCard
                    // An entry without its own cover inherits the deck's.
                    game={{ ...m, sgdb_cover_url: m.sgdb_cover_url ?? deck.cover_url }}
                    to={`/games/${m.platform_game_id}`}
                    onClick={onOpen}
                    showRemaining={showRemaining}
                    artLayoutId={`deck-art-${m.platform_game_id}`}
                  />
                </motion.div>
                );
              })}
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </LayoutGroup>
  );
}
