import { platformLabel } from "../../../lib/platforms";
import { RARITY_TIER_CLASS, rarityTier } from "../../../lib/rarity";
import type { WidgetContext } from "./types";

/**
 * Rarest locked achievements in the games you're currently playing — the
 * shortlist you'd actually try for tonight, rather than the rarest thing in
 * a 400-game library you haven't launched in two years.
 */
export function ChaseListWidget({ chaseList, navigate }: WidgetContext) {
  return (
    <div>
      <div className="space-y-2">
        {chaseList.map((a) => (
          <button
            key={`${a.platform_game_id}-${a.platform_ach_id}`}
            onClick={() => navigate(`/games/${a.platform_game_id}`)}
            className="flex w-full items-center gap-3 rounded-lg bg-ink-800 px-3 py-2 text-left transition hover:bg-ink-700"
          >
            {a.icon_url ? (
              <img src={a.icon_url} alt="" className="h-8 w-8 shrink-0 rounded grayscale" />
            ) : (
              <div className="h-8 w-8 shrink-0 rounded bg-ink-700" />
            )}
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-slate-100">{a.name}</div>
              <div className="truncate text-xs text-muted">
                {a.game_name} · {platformLabel(a.platform)}
              </div>
            </div>
            <div className={`shrink-0 text-xs font-semibold ${RARITY_TIER_CLASS[rarityTier(a.rarity_pct)]}`}>
              {a.rarity_pct}%
            </div>
          </button>
        ))}
      </div>
      {/* The card header used to carry this; the widget shell's title bar has
          no room for it, and it is the way out of the "only what I'm playing"
          filter, so it sits under the list instead. */}
      <button
        onClick={() => navigate("/achievements?unlocked=false&sort=rarity")}
        className="mt-3 text-xs text-muted transition hover:text-slate-200"
      >
        See rarest locked in your whole library →
      </button>
    </div>
  );
}
