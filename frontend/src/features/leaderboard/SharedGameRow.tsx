import { Crown, Gamepad2 } from "lucide-react";
import { Surface } from "../../components/ui";
import { platformLabel } from "../../lib/platforms";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import type { SharedGame } from "../../types";

export function SharedGameRow({ game, onCompare }: { game: SharedGame; onCompare: () => void }) {
  const leader = game.players[0];
  return (
    <Surface
      as="button"
      onClick={onCompare}
      className="w-full p-3.5 text-left transition hover:border-ink-600 sm:p-4"
    >
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center overflow-hidden rounded-lg bg-ink-700 text-muted">
          {game.sgdb_cover_url || game.icon_url ? (
            <img src={imgUrl(game.sgdb_cover_url || game.icon_url) || ""} onError={imgUrlFallback} alt="" className="h-full w-full object-cover" />
          ) : (
            <Gamepad2 size={16} />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate font-semibold text-slate-100">{game.name}</div>
          <div className="text-xs text-faint">{platformLabel(game.platform)}</div>
        </div>
      </div>

      <div className="mt-3 space-y-2">
        {game.players.map((p) => {
          const isLeader = p.user_id === leader.user_id && p.completion_pct > 0;
          return (
            <div key={p.user_id} className="flex items-center gap-2.5">
              <div className="w-24 flex-shrink-0 truncate text-xs text-muted sm:w-28">
                {p.display_name || p.username}
                {isLeader && game.players.length > 1 && (
                  <Crown size={11} className="ml-1 inline text-amber-400" />
                )}
              </div>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-ink-800">
                <div
                  className={`h-full rounded-full ${isLeader ? "bg-amber-400" : "bg-accent"}`}
                  style={{ width: `${Math.min(100, Math.round(p.completion_pct))}%` }}
                />
              </div>
              <div className="w-16 flex-shrink-0 text-right text-xs tabular-nums text-muted">
                {p.earned}/{p.total}
              </div>
            </div>
          );
        })}
      </div>
    </Surface>
  );
}
