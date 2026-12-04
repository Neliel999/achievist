import { useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Play } from "lucide-react";
import { ProgressBar } from "../components/ui";
import { fmtPlaytime, fmtRelative } from "../lib/format";
import { platformLabel } from "../lib/platforms";
import type { Game } from "../types";
import type { WidgetContext } from "./types";

/** Swipe distance (px) that counts as a deliberate swipe, not a tap. */
const SWIPE_PX = 40;

function GameSlide({ g, navigate }: { g: Game; navigate: (path: string) => void }) {
  // The cover is the element that makes this read as a game rather than a
  // list row, so it falls back through the portrait/IGDB art the rest of the
  // app prefers before giving up on a plain icon.
  const art = g.sgdb_cover_url ?? g.igdb_cover_url ?? g.icon_url;
  const played = fmtPlaytime(g.playtime_minutes);

  return (
    <button
      onClick={() => navigate(`/games/${g.platform_game_id}`)}
      aria-label={`Open ${g.name}`}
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

        <div className="mt-2 flex items-center gap-2">
          <ProgressBar pct={g.completion_pct} className="h-1.5 flex-1" />
          <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-200">
            {Math.round(g.completion_pct)}%
          </span>
        </div>
        <div className="mt-1 text-[11px] text-faint">
          {g.earned_achievements} of {g.total_achievements} achievements
        </div>
      </div>
    </button>
  );
}

/**
 * "Pick up where you left off": a swipeable carousel over your last played
 * games. How many games the carousel holds is the widget's `count` setting
 * (1..20, default 5); swiping works on touch, the arrow buttons cover mouse
 * and keyboard, and the dots announce position to screen readers.
 *
 * The data is the same /api/games the Games tab uses, sorted `recent`, so
 * there is no new endpoint behind this and no new field to keep in sync.
 */
export function LastPlayedWidget({ recentGames, count, navigate }: WidgetContext & { count: number }) {
  const games = recentGames.slice(0, Math.max(1, Math.floor(count)));
  const [index, setIndex] = useState(0);
  const touchX = useRef<number | null>(null);

  if (games.length === 0) return null;
  const current = Math.min(index, games.length - 1);
  const go = (delta: -1 | 1) =>
    setIndex((i) => Math.min(Math.max(i + delta, 0), games.length - 1));

  return (
    <div
      role="region"
      aria-roledescription="carousel"
      aria-label="Recently played games"
      onTouchStart={(e) => {
        touchX.current = e.touches[0].clientX;
      }}
      onTouchEnd={(e) => {
        if (touchX.current === null) return;
        const dx = e.changedTouches[0].clientX - touchX.current;
        if (Math.abs(dx) >= SWIPE_PX) go(dx < 0 ? 1 : -1);
        touchX.current = null;
      }}
    >
      <div aria-live="polite">
        <GameSlide g={games[current]} navigate={navigate} />
      </div>
      {games.length > 1 && (
        <div className="mt-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5" aria-hidden="true">
            {games.map((g, i) => (
              <span
                key={g.platform_game_id}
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
