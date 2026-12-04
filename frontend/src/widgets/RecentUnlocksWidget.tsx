import { Trophy } from "lucide-react";
import { fmtRelative } from "../lib/format";
import type { WidgetContext } from "./types";

/**
 * The newest unlocks across the household — the same feed App.tsx polls for
 * its toasts, read here as a list instead of a one-at-a-time popup, so
 * something unlocked while you weren't looking is still on screen.
 *
 * Only opted-in family members appear (/api/activity/family applies the same
 * privacy gate as the leaderboard), so each row says whose unlock it was.
 */
export function RecentUnlocksWidget({ recentUnlocks, navigate }: WidgetContext) {
  return (
    <ul className="space-y-1.5">
      {recentUnlocks.map((e) => (
        <li key={`${e.username}-${e.unlocked_at}-${e.achievement_name}`}>
          <button
            onClick={() => navigate(`/games/${e.platform_game_id}`)}
            className="flex w-full items-center gap-2.5 rounded-lg bg-ink-800/70 px-2.5 py-1.5 text-left transition hover:bg-ink-700"
          >
            {e.icon_url ? (
              <img src={e.icon_url} alt="" className="h-7 w-7 shrink-0 rounded" />
            ) : (
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded bg-ink-700 text-faint">
                <Trophy size={13} />
              </span>
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-medium text-slate-100">
                {e.achievement_name ?? "Achievement unlocked"}
              </span>
              <span className="block truncate text-[11px] text-muted">
                {e.is_you ? "You" : e.display_name || e.username} · {e.game_name}
                {e.points ? ` · +${e.points} pts` : ""}
              </span>
            </span>
            <span className="shrink-0 text-[10px] text-faint">{fmtRelative(e.unlocked_at)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
