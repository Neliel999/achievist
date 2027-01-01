import { Target } from "lucide-react";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { platformLabel } from "../../lib/platforms";
import { RARITY_TIER_CLASS, rarityTier } from "../../lib/rarity";
import { Surface } from "../../components/ui";
import type { ChaseListItem } from "../../types";

export type ChaseListCardProps = {
  items: ChaseListItem[];
  onOpenGame: (platformGameId: number) => void;
  onSeeRarestLocked: () => void;
};

export function ChaseListCard({ items, onOpenGame, onSeeRarestLocked }: ChaseListCardProps) {
  return (
    <Surface className="p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-200">
          <Target size={15} className="text-faint" /> Chase list
          <span className="font-normal text-faint">— rarest locked, in what you're playing now</span>
        </div>
        <button
          onClick={onSeeRarestLocked}
          className="shrink-0 text-xs text-muted transition hover:text-slate-200"
        >
          See rarest locked in your whole library →
        </button>
      </div>
      <div className="space-y-2">
        {items.map((a) => (
          <button
            key={`${a.platform_game_id}-${a.platform_ach_id}`}
            onClick={() => onOpenGame(a.platform_game_id)}
            className="flex w-full items-center gap-3 rounded-lg bg-ink-800 px-3 py-2 text-left transition hover:bg-ink-700"
          >
            {a.icon_url ? (
              <img src={imgUrl(a.icon_url)} onError={imgUrlFallback} alt="" className="h-8 w-8 shrink-0 rounded grayscale" />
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
    </Surface>
  );
}
