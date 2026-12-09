import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Play } from "lucide-react";
import { ProgressBar } from "../../../components/ui";
import { fmtPlaytime, fmtRelative } from "../../../lib/format";
import { platformLabel } from "../../../lib/platforms";
import type { Game } from "../../../types";
import type { WidgetContext } from "./types";

/** Pointer travel (px) that counts as a deliberate swipe, not a tap. */
const SWIPE_PX = 40;
/** Snap-back animation when a drag releases (ui-refresh motion language). */
const SNAP_MS = 180;

function Meta({ g }: { g: Game }) {
  const played = fmtPlaytime(g.playtime_minutes);
  return (
    <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
      <span>{platformLabel(g.platform)}</span>
      {g.last_played_at && (
        <>
          <span aria-hidden className="text-faint">·</span>
          <span>played {fmtRelative(g.last_played_at)}</span>
        </>
      )}
      {played && (
        <>
          <span aria-hidden className="text-faint">·</span>
          <span>{played}</span>
        </>
      )}
    </div>
  );
}

function Progress({ g }: { g: Game }) {
  return (
    <>
      <div className="mt-2 flex items-center gap-2">
        <ProgressBar pct={g.completion_pct} className="h-1.5 flex-1" />
        <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-200">
          {Math.round(g.completion_pct)}%
        </span>
      </div>
      <div className="mt-1 text-[11px] text-faint">
        {g.earned_achievements} of {g.total_achievements} achievements
      </div>
    </>
  );
}

/** Compact slide: cover thumbnail left, text right — for narrow widgets. */
function CompactSlide({ g, active, onOpen }: { g: Game; active: boolean; onOpen: () => void }) {
  const art = g.sgdb_cover_url ?? g.igdb_cover_url ?? g.icon_url;
  return (
    <button
      onClick={onOpen}
      aria-label={`Open ${g.name}`}
      tabIndex={active ? 0 : -1}
      className="group flex w-full items-center gap-4 rounded-xl text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/70"
    >
      <div className="relative h-24 w-24 shrink-0 overflow-hidden rounded-xl bg-ink-800 ring-1 ring-line">
        {art ? (
          <img
            src={art}
            alt=""
            className="h-full w-full object-cover transition duration-200 group-hover:scale-105"
          />
        ) : (
          <span className="flex h-full w-full items-center justify-center text-faint">
            <Play size={22} />
          </span>
        )}
        {/* A permanent play affordance: the whole block is the button, but a
            cover with no affordance reads as decoration. */}
        <span className="absolute bottom-1 right-1 flex h-6 w-6 items-center justify-center rounded-full bg-ink-950/80 text-slate-100 ring-1 ring-white/15">
          <Play size={11} className="ml-0.5" />
        </span>
      </div>
      <div className="min-w-0 flex-1">
        <div className="truncate text-base font-semibold text-slate-100">{g.name}</div>
        <Meta g={g} />
        <Progress g={g} />
      </div>
    </button>
  );
}

/** Hero slide: the cover fills the whole widget, text over a gradient — for
 *  wide/tall widgets, where the art is the point. */
function HeroSlide({ g, active, onOpen }: { g: Game; active: boolean; onOpen: () => void }) {
  const art = g.sgdb_cover_url ?? g.igdb_cover_url ?? g.icon_url;
  return (
    <button
      onClick={onOpen}
      aria-label={`Open ${g.name}`}
      tabIndex={active ? 0 : -1}
      className="group relative block h-full min-h-40 w-full overflow-hidden rounded-xl text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/70"
    >
      {art ? (
        <img
          src={art}
          alt=""
          className="absolute inset-0 h-full w-full object-cover transition duration-300 group-hover:scale-105"
        />
      ) : (
        <span className="absolute inset-0 flex items-center justify-center bg-ink-800 text-faint">
          <Play size={32} />
        </span>
      )}
      <span aria-hidden className="absolute inset-0 bg-gradient-to-t from-ink-950/95 via-ink-950/35 to-transparent" />
      <span className="relative flex h-full min-h-40 flex-col justify-end p-4">
        <span className="truncate text-lg font-bold text-slate-50 drop-shadow">{g.name}</span>
        <Meta g={g} />
        <span className="mt-2 block">
          <Progress g={g} />
        </span>
      </span>
    </button>
  );
}

/**
 * "Pick up where you left off": a swipeable carousel over your last played
 * games. How many games it holds is the widget's `count` setting (1..20,
 * default 5), and `autoplaySec` (0..60, default 5, 0 = off) auto-advances it
 * with wrap-around, pausing on hover or while dragging and restarting the
 * timer on any manual navigation.
 *
 * Swiping is gradual: the track follows the pointer (translateX) while
 * dragging and snaps with an animated transition on release — mouse drag or
 * finger (pointer events, `touch-pan-y` so vertical scrolling still works).
 * The arrow buttons stay as the keyboard path, and the dots show position.
 *
 * Wide widgets (span >= 3 cols) get a hero slide — the SteamGridDB/IGDB cover
 * fills the whole card with the text over a gradient; narrow ones keep the
 * compact row.
 *
 * The data is the same /api/games the Games tab uses, sorted `recent`, so
 * there is no new endpoint behind this and no new field to keep in sync.
 */
export function LastPlayedWidget({
  recentGames,
  count,
  autoplaySec = 5,
  wide,
  navigate,
}: WidgetContext & { count: number; autoplaySec?: number; wide: boolean }) {
  const games = recentGames.slice(0, Math.max(1, Math.floor(count)));
  const [index, setIndex] = useState(0);
  // Live pointer offset (px) while dragging; the track translates by it.
  const [dragX, setDragX] = useState(0);
  const [dragging, setDragging] = useState(false);
  // Hover pauses the auto-advance; an in-flight pointer drag pauses it too.
  const [hover, setHover] = useState(false);
  const paused = hover || dragging;
  const startX = useRef<number | null>(null);
  // Set when a pointer drag turned out to be a swipe, so the click that
  // follows the pointerup doesn't also open the game.
  const swiped = useRef(false);

  const current = Math.min(index, Math.max(games.length - 1, 0));
  const go = (delta: -1 | 1) => setIndex((i) => Math.min(Math.max(i + delta, 0), games.length - 1));

  // Auto-advance with wrap-around. `current` in the deps restarts the timer
  // after every move — manual or automatic — so a manual swipe resets it.
  useEffect(() => {
    if (!autoplaySec || games.length < 2 || paused) return;
    const t = window.setTimeout(() => setIndex((i) => (i + 1) % games.length), autoplaySec * 1000);
    return () => window.clearTimeout(t);
  }, [autoplaySec, paused, current, games.length]);

  if (games.length === 0) return null;

  const g = games[current];
  const open = () => {
    if (swiped.current) {
      swiped.current = false;
      return;
    }
    navigate(`/games/${g.platform_game_id}`);
  };

  const onPointerDown = (e: React.PointerEvent) => {
    startX.current = Number.isFinite(e.clientX) ? e.clientX : 0;
    setDragging(true);
    setDragX(0);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (startX.current === null) return;
    const x = Number.isFinite(e.clientX) ? e.clientX : startX.current;
    setDragX(x - startX.current);
  };
  const endDrag = (e: React.PointerEvent) => {
    if (startX.current === null) return;
    const x = Number.isFinite(e.clientX) ? e.clientX : startX.current;
    const dx = x - startX.current;
    startX.current = null;
    setDragging(false);
    setDragX(0); // release: the track snaps (transition is on when not dragging)
    if (Math.abs(dx) >= SWIPE_PX) {
      go(dx < 0 ? 1 : -1);
      swiped.current = true;
    } else if (Math.abs(dx) > 10) {
      swiped.current = true; // a small drag still shouldn't open the game
    }
  };

  return (
    <div
      role="region"
      aria-roledescription="carousel"
      aria-label="Recently played games"
      className="flex h-full touch-pan-y flex-col"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
    >
      <div aria-live="polite" className="min-h-0 flex-1 overflow-hidden">
        <div
          data-testid="lp-track"
          className="flex h-full"
          style={{
            transform: `translateX(calc(${-current * 100}% + ${dragX}px))`,
            transition: dragging ? "none" : `transform ${SNAP_MS}ms ease-out`,
          }}
        >
          {games.map((game, i) => (
            <div
              key={game.platform_game_id}
              data-active={i === current}
              aria-hidden={i !== current}
              className="h-full w-full shrink-0"
            >
              {wide ? (
                <HeroSlide g={game} active={i === current} onOpen={open} />
              ) : (
                <CompactSlide g={game} active={i === current} onOpen={open} />
              )}
            </div>
          ))}
        </div>
      </div>
      {games.length > 1 && (
        <div className="mt-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5" aria-hidden="true">
            {games.map((game, i) => (
              <span
                key={game.platform_game_id}
                className={`h-1.5 rounded-full transition-all ${
                  i === current ? "w-4 bg-accent" : "w-1.5 bg-line"
                }`}
              />
            ))}
          </div>
          <span className="text-[11px] tabular-nums text-faint" aria-hidden="true">
            {current + 1} / {games.length}
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => go(-1)}
              disabled={current === 0}
              aria-label="Previous game"
              className="flex h-7 w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft size={14} />
            </button>
            <button
              type="button"
              onClick={() => go(1)}
              disabled={current === games.length - 1}
              aria-label="Next game"
              className="flex h-7 w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
