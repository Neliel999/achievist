import { Play } from "lucide-react";
import { ProgressBar } from "../components/ui";
import { fmtPlaytime, fmtRelative } from "../lib/format";
import { platformLabel } from "../lib/platforms";
import type { WidgetContext } from "./types";

/**
 * What you had open last: cover, name, time played, achievements earned and
 * completion — the "pick up where you left off" panel, which is the thing a
 * console home screen is actually for.
 *
 * The data is the same /api/games the Games tab uses, sorted `recent` and
 * limited to one row, so there is no new endpoint behind this and no new
 * field to keep in sync.
 */
export function LastPlayedWidget({ lastPlayed, navigate }: WidgetContext) {
  const g = lastPlayed;
  if (!g) return null;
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
