import { useLocation, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Check, Lock, Trophy } from "lucide-react";
import { QueryBoundary } from "../../components/QueryBoundary";
import { platformLabel } from "../../lib/platforms";
import { RARITY_TIER_CLASS, rarityTier } from "../../lib/rarity";
import { GuideLink } from "../../components/GuideLink";
import { fmtDate } from "../../lib/format";
import { Surface } from "../../components/ui";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { useCompareGame } from "./hooks";

export function GameComparePage() {
  const { id } = useParams<{ id: string }>();
  const platformGameId = Number(id);
  const { data, error, isError, isPending } = useCompareGame(platformGameId);
  const navigate = useNavigate();
  const location = useLocation();

  function back() {
    if (location.key !== "default") navigate(-1);
    else navigate("/");
  }

  return (
    <div>
      <button
        onClick={back}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted transition hover:text-slate-200"
      >
        <ArrowLeft size={15} /> Back to Leaderboard
      </button>

      <QueryBoundary
        isPending={isPending}
        isError={isError}
        error={error}
        data={data}
        fallback="Couldn't load this comparison."
        loading={
          <Surface className="">
            <div className="py-16 text-center text-muted">Loading…</div>
          </Surface>
        }
        renderError={(message) => (
          <Surface className="">
            <div className="border-b border-line p-4">
              <h2 className="truncate text-base font-semibold text-slate-100">
                Comparison unavailable
              </h2>
            </div>
            <div role="alert" className="p-4 text-sm text-red-300">
              {message}
            </div>
          </Surface>
        )}
      >
        {(comparison) => (
          <Surface className="">
            <div className="border-b border-line p-4">
              <h2 className="truncate text-base font-semibold text-slate-100">
                {comparison.game.name}
              </h2>
              <div className="text-xs text-faint">{platformLabel(comparison.game.platform)}</div>
            </div>

            <div className="overflow-x-auto">
              <div style={{ minWidth: 280 + comparison.owners.length * 88 }}>
                {/* sticky header row naming each owner column */}
                <div className="sticky top-0 z-10 flex items-center gap-3 border-b border-line bg-ink-850 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-faint">
                  <div className="min-w-[160px] flex-1">Achievement</div>
                  {comparison.owners.map((o) => (
                    <div
                      key={o.user_id}
                      className="flex w-20 flex-shrink-0 justify-center truncate text-center"
                      title={o.display_name || o.username}
                    >
                      {o.display_name || o.username}
                    </div>
                  ))}
                  <div className="w-[72px] flex-shrink-0" />
                </div>

                <div className="divide-y divide-line">
                  {comparison.achievements.map((a) => {
                    const tier = a.rarity_pct != null ? rarityTier(a.rarity_pct) : null;
                    return (
                      <div key={a.id} className="flex items-center gap-3 px-4 py-3">
                        <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center overflow-hidden rounded-lg bg-ink-700 text-muted">
                          {a.icon_url ? (
                            <img
                              src={imgUrl(a.icon_url)}
                              onError={imgUrlFallback}
                              alt=""
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <Trophy size={15} />
                          )}
                        </div>
                        <div className="min-w-[160px] flex-1">
                          <div className="truncate text-sm font-medium text-slate-100">
                            {a.name || "Hidden achievement"}
                          </div>
                          <div className="flex items-center gap-2 text-xs text-faint">
                            {tier && <span className={RARITY_TIER_CLASS[tier]}>{tier}</span>}
                            {a.points != null && <span>{a.points} pts</span>}
                          </div>
                        </div>
                        {comparison.owners.map((o) => {
                          const u = a.per_user.find((p) => p.user_id === o.user_id);
                          return (
                            <div
                              key={o.user_id}
                              className="flex w-20 flex-shrink-0 justify-center"
                            >
                              {u?.unlocked ? (
                                <span
                                  className="flex h-6 w-6 items-center justify-center rounded-full bg-good/15 text-good"
                                  title={
                                    u.unlocked_at
                                      ? fmtDate(u.unlocked_at) ?? undefined
                                      : undefined
                                  }
                                >
                                  <Check size={13} />
                                </span>
                              ) : (
                                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-ink-800 text-faint">
                                  <Lock size={11} />
                                </span>
                              )}
                            </div>
                          );
                        })}
                        <div className="flex w-[72px] flex-shrink-0 justify-center">
                          <GuideLink
                            platform={comparison.game.platform}
                            gameName={comparison.game.name}
                            achievementName={a.name}
                            achievementGuideUrl={a.guide_url}
                            gameGuideUrl={comparison.game.guide_url}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </Surface>
        )}
      </QueryBoundary>
    </div>
  );
}
