import { ProgressBar } from "../components/ui";
import { fmtPlaytime } from "../lib/format";
import { platformLabel } from "../lib/platforms";
import type { WidgetContext } from "./types";

/**
 * Per-platform completion: games, achievements earned of possible, and the
 * share of it all. Rows are ordered by game count, which is what the summary
 * already sorts on — the platform you own the most on is the one whose
 * completion figure actually matters.
 *
 * The playtime column only appears when at least one platform reports it:
 * Steam and PSN do, Xbox does not, and a column of em-dashes is noise.
 */
export function PlatformBreakdownWidget({ byPlatform, navigate }: WidgetContext) {
  const showPlaytime = byPlatform.some((p) => (p.total_playtime_minutes ?? 0) > 0);

  return (
    <ul className="space-y-2">
      {byPlatform.map((p) => {
        const played = fmtPlaytime(p.total_playtime_minutes);
        return (
          <li key={p.platform}>
            <button
              onClick={() => navigate(`/?tab=games&platform=${encodeURIComponent(p.platform)}`)}
              aria-label={`Show ${platformLabel(p.platform)} games`}
              className="w-full rounded-lg bg-ink-800 px-3 py-2 text-left transition hover:bg-ink-700"
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 truncate text-sm font-medium text-slate-100">
                  {platformLabel(p.platform)}
                  <span className="ml-2 text-[11px] font-normal text-faint">
                    {p.games} {p.games === 1 ? "game" : "games"}
                  </span>
                </span>
                <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-200">
                  {Math.round(p.pct)}%
                </span>
              </div>
              <ProgressBar pct={p.pct} className="mt-1.5 h-1.5" />
              <div className="mt-1 flex justify-between gap-2 text-[11px] text-faint">
                <span className="tabular-nums">
                  {p.earned.toLocaleString()} / {p.possible.toLocaleString()} achievements
                </span>
                {showPlaytime && played && <span>{played}</span>}
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
