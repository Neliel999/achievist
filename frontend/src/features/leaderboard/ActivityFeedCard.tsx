import { Activity } from "lucide-react";
import { Surface } from "../../components/ui";
import { fmtRelative } from "../../lib/format";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import type { FamilyUnlockEvent } from "../../types";

function ActivityRow({ event }: { event: FamilyUnlockEvent }) {
  return (
    <div className="flex items-center gap-3 rounded-lg bg-ink-800 px-3 py-2">
      {event.icon_url ? (
        <img src={imgUrl(event.icon_url)} onError={imgUrlFallback} alt="" className="h-8 w-8 shrink-0 rounded" />
      ) : (
        <div className="h-8 w-8 shrink-0 rounded bg-ink-700" />
      )}
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium text-slate-100">
          {event.achievement_name || "Achievement unlocked"}
        </div>
        <div className="truncate text-xs text-muted">
          {event.is_you ? "You" : event.display_name || event.username} · {event.game_name}
        </div>
      </div>
      <div className="shrink-0 text-xs text-faint">{fmtRelative(event.unlocked_at)}</div>
    </div>
  );
}

export function ActivityFeedCard({ events }: { events: FamilyUnlockEvent[] }) {
  return (
    <Surface className="mb-8 p-4">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
        <Activity size={15} className="text-faint" /> Family Activity
      </div>
      {events.length === 0 ? (
        <div className="py-6 text-center text-sm text-muted">
          No recent activity yet — achievements will show up here as they're unlocked.
        </div>
      ) : (
        <div className="max-h-80 space-y-2 overflow-y-auto">
          {events.map((e, i) => (
            <ActivityRow key={`${e.unlocked_at}-${e.username}-${i}`} event={e} />
          ))}
        </div>
      )}
    </Surface>
  );
}
