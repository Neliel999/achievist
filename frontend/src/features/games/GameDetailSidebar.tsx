import type { GameDetail } from "../../types";
import { RarityBar } from "../../components/ui";
import { RARITY_TIER_CLASS, RARITY_TIER_HEX } from "../../lib/rarity";
import type { HltbPart } from "./gameDetailViewModel";

export function GameDetailSidebar({
  game,
  hltbParts,
}: {
  game: GameDetail;
  hltbParts: HltbPart[];
}) {
  return (
    <div className="space-y-3 lg:border-l lg:border-line/50 lg:pl-4">
      {hltbParts.length > 1 && (
        <div className="rounded-lg border border-line/50 bg-ink-900/50 p-3 backdrop-blur-sm">
          <div className="mb-1.5 text-xs font-semibold text-slate-200">Time to beat</div>
          <div className="space-y-1 text-xs text-muted">
            {hltbParts.map(([label, v]) => (
              <div key={label} className="flex justify-between">
                <span>{label}</span>
                <span className="text-slate-300">{v}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {game.rarity_summary.length > 0 && (
        <div className="rounded-lg border border-line/50 bg-ink-900/50 p-3 backdrop-blur-sm">
          <div className="mb-1.5 text-xs font-semibold text-slate-200">Rarity breakdown</div>
          <RarityBar
            segments={game.rarity_summary.map((r) => ({
              label: r.tier,
              count: r.cnt,
              color: RARITY_TIER_HEX[r.tier],
              textClass: RARITY_TIER_CLASS[r.tier],
            }))}
          />
        </div>
      )}
    </div>
  );
}
