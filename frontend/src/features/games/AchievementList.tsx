import { Lock, Trophy } from "lucide-react";
import type { Achievement, GameDetail } from "../../types";
import { GuideLink } from "../../components/GuideLink";
import { fmtDate } from "../../lib/format";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { RARITY_TIER_CLASS, rarityTier } from "../../lib/rarity";

export function AchievementList({
  game,
  achs,
  visibleAchs,
}: {
  game: GameDetail;
  achs: Achievement[];
  visibleAchs: Achievement[];
}) {
  return achs.length === 0 ? (
    <div className="py-10 text-center text-muted">No achievement details stored.</div>
  ) : visibleAchs.length === 0 ? (
    <div className="py-10 text-center text-muted">No achievements match your filters.</div>
  ) : (
    <ul className="space-y-1">
      {visibleAchs.map((a) => {
        const unlocked = !!a.unlocked;
        return (
          <li
            key={a.platform_ach_id}
            className={`flex items-center gap-3 rounded-lg border p-2 transition hover:border-accent/30 hover:bg-ink-800/50 ${
              unlocked ? "border-line/40 bg-ink-800/50" : "border-line/30 bg-ink-900/40"
            }`}
          >
            <div className="relative h-11 w-11 flex-shrink-0 overflow-hidden rounded-md bg-ink-900">
              {a.icon_url ? (
                <img
                  src={imgUrl(a.icon_url)} onError={imgUrlFallback}
                  alt=""
                  className={`h-full w-full object-cover ${unlocked ? "" : "grayscale"}`}
                  loading="lazy"
                />
              ) : (
                <div className="flex h-full w-full items-center justify-center text-faint">
                  <Trophy size={16} />
                </div>
              )}
              {!unlocked && (
                <div className="absolute inset-0 flex items-center justify-center bg-black/40">
                  <Lock size={13} className="text-slate-300" />
                </div>
              )}
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-slate-100">{a.name || a.platform_ach_id}</div>
              {a.description && <div className="truncate text-xs text-muted">{a.description}</div>}
            </div>
            <div className="flex-shrink-0 text-right">
              {a.rarity_pct != null && (
                <div className={`text-xs font-semibold ${RARITY_TIER_CLASS[rarityTier(a.rarity_pct)]}`}>
                  {a.rarity_pct}%
                </div>
              )}
              {unlocked && fmtDate(a.unlocked_at) && (
                <div className="text-[11px] text-faint">{fmtDate(a.unlocked_at)}</div>
              )}
            </div>
            {!unlocked && (
              <GuideLink
                platform={game.platform}
                gameName={game.name}
                achievementName={a.name}
                achievementGuideUrl={a.guide_url}
                gameGuideUrl={game.guide_url}
              />
            )}
          </li>
        );
      })}
    </ul>
  );
}
