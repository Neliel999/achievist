import { Zap } from "lucide-react";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { platformLabel } from "../../lib/platforms";
import { ProgressBar, Surface } from "../../components/ui";
import type { QuickWinItem } from "./hooks";

export type QuickWinsCardProps = {
  items: QuickWinItem[];
  onOpenGame: (platformGameId: number) => void;
};

export function QuickWinsCard({ items, onOpenGame }: QuickWinsCardProps) {
  return (
    <Surface className="p-4">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
        <Zap size={15} className="text-faint" /> Quick wins
        <span className="font-normal text-faint">— closest to done</span>
      </div>
      <div className="space-y-2">
        {items.map((g) => (
          <button
            key={g.platform_game_id}
            onClick={() => onOpenGame(g.platform_game_id)}
            className="flex w-full items-center gap-3 rounded-lg bg-ink-800 px-3 py-2 text-left transition hover:bg-ink-700"
          >
            {g.icon_url ? (
              <img src={imgUrl(g.icon_url)} onError={imgUrlFallback} alt="" className="h-8 w-8 shrink-0 rounded" />
            ) : (
              <div className="h-8 w-8 shrink-0 rounded bg-ink-700" />
            )}
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-slate-100">{g.name}</div>
              <div className="mt-1 flex items-center gap-2">
                <ProgressBar pct={g.completion_pct} className="h-1.5 max-w-40 flex-1" label={`${g.name} completion`} />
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
    </Surface>
  );
}
