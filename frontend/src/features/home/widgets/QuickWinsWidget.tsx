import { platformLabel } from "../../../lib/platforms";
import type { WidgetContext } from "./types";

/**
 * The games closest to 100%, fewest achievements remaining first — the
 * "actually finishable tonight" list. Empty when nothing is in progress, and
 * then the whole card is dropped by Home (it would be a panel of nothing).
 */
export function QuickWinsWidget({ quickWins, navigate }: WidgetContext) {
  return (
    <div className="space-y-2">
      {quickWins.map((g) => (
        <button
          key={g.platform_game_id}
          onClick={() => navigate(`/games/${g.platform_game_id}`)}
          className="flex w-full items-center gap-3 rounded-lg bg-ink-800 px-3 py-2 text-left transition hover:bg-ink-700"
        >
          {g.icon_url ? (
            <img src={g.icon_url} alt="" className="h-8 w-8 shrink-0 rounded" />
          ) : (
            <div className="h-8 w-8 shrink-0 rounded bg-ink-700" />
          )}
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium text-slate-100">{g.name}</div>
            <div className="mt-1 flex items-center gap-2">
              <div className="h-1.5 max-w-40 flex-1 overflow-hidden rounded-full bg-ink-900/80">
                <div className="h-full rounded-full bg-accent-soft" style={{ width: `${g.completion_pct}%` }} />
              </div>
              <span className="shrink-0 text-[11px] text-muted">{platformLabel(g.platform)}</span>
            </div>
          </div>
          <div className="shrink-0 text-right text-xs font-semibold text-slate-200">
            {g.remaining} left
            <div className="font-normal text-faint">{Math.round(g.completion_pct)}%</div>
          </div>
        </button>
      ))}
    </div>
  );
}
