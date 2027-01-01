import { useState } from "react";
import { ChevronDown, Crown, History, Medal, Trophy } from "lucide-react";
import { fmtDate, fmtRelative } from "../../lib/format";
import { milestoneTier } from "../../lib/milestoneTier";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { ProgressRing, Surface } from "../../components/ui";
import type { MilestoneTrack, MilestonesResponse } from "../../types";

// A milestone crossed within this many days still reads as "just happened",
// and gets the celebratory treatment rather than being filed away as history.
const MILESTONE_FRESH_DAYS = 30;

function daysSince(iso: string): number {
  return (Date.now() - new Date(iso).getTime()) / 86_400_000;
}

function MilestoneTrackCard({
  label,
  unit,
  icon,
  track,
  onOpenAchievements,
}: {
  label: string;
  // Takes the count because the first milestone in both tracks can be 1
  // ("1 game mastered", not "1 games mastered").
  unit: (n: number) => string;
  icon: React.ReactNode;
  track: MilestoneTrack;
  onOpenAchievements: () => void;
}) {
  const latest = track.reached[0] ?? null;
  const badge = milestoneTier(latest?.tier);
  const fresh = !!latest?.reached_at && daysSince(latest.reached_at) <= MILESTONE_FRESH_DAYS;
  const next = track.next;
  // Progress runs from zero rather than from the last milestone: "1,240 of
  // 2,500" is the number people actually track toward, and it keeps the gauge
  // comparable between the two cards. It is drawn once, as the ring around the
  // number — a second bar underneath said the same thing twice.
  const pct = next ? Math.min(100, (next.current / next.threshold) * 100) : 100;
  const [historyOpen, setHistoryOpen] = useState(false);
  // One panel id per card, so the History toggle's aria-controls points at the
  // list it actually owns (the two tracks render the same component twice).
  const historyId = `milestone-history-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;

  return (
    <Surface variant={fresh ? "accent-strong" : "solid"} className="relative p-4">
      <div className="flex items-center justify-between gap-2 text-xs uppercase tracking-wide text-faint">
        <span className="flex items-center gap-2">
          {icon}
          {label}
        </span>
        {track.points_earned > 0 && (
          <span className="tabular-nums normal-case tracking-normal">
            {track.points_earned.toLocaleString()} pts
          </span>
        )}
      </div>

      {latest ? (
        <div className="mt-3 flex items-center gap-3">
          {/* The landmark number lives in the ring, and the ring is filled by
              progress toward the *next* one — the number you passed and the
              distance to the next are one object instead of two. */}
          <ProgressRing
            pct={pct}
            size={68}
            stroke={5}
            label={latest.threshold.toLocaleString()}
            labelClassName="text-lg font-bold"
          />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="text-sm text-muted">{unit(latest.threshold)}</span>
              <span
                className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${badge.pill} ${badge.text}`}
              >
                {badge.label}
              </span>
              {fresh && (
                <span className="rounded-md bg-accent/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-accent">
                  New
                </span>
              )}
            </div>
            <div className="mt-1 truncate text-xs text-muted">
              {latest.achievement_name
                ? `${latest.achievement_name} · ${latest.game_name}`
                : latest.game_name ?? "milestone passed"}
            </div>
            <div className={`mt-0.5 text-[11px] font-semibold tabular-nums ${badge.text}`}>
              +{latest.points.toLocaleString()} pts
            </div>
            {latest.reached_at && (
              <div className="mt-0.5 text-[11px] text-faint">
                {fresh ? fmtRelative(latest.reached_at) : fmtDate(latest.reached_at)}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="mt-3 text-sm text-muted">No milestones yet — the first one's in reach.</div>
      )}

      {next && (
        <div className="mt-3 flex items-baseline justify-between gap-2 text-xs">
          <span className="min-w-0 text-muted">
            Next: <span className="font-semibold text-slate-200">{next.threshold.toLocaleString()}</span>
            <span className={`ml-1.5 font-medium ${milestoneTier(next.tier).text}`}>
              {milestoneTier(next.tier).label} · +{next.points.toLocaleString()}
            </span>
          </span>
          <span className="shrink-0 tabular-nums text-faint">{next.remaining.toLocaleString()} to go</span>
        </div>
      )}

      {track.reached.length > 0 && (
        // z-20 keeps the toggle above the card-wide link overlay at the bottom
        // of this component, so it is still clickable (and still focusable).
        <div className="relative z-20 mt-3 border-t border-line/60 pt-2">
          <button
            type="button"
            onClick={() => setHistoryOpen((open) => !open)}
            aria-expanded={historyOpen}
            aria-controls={historyId}
            className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-[11px] font-medium text-muted transition hover:bg-ink-800 hover:text-slate-200"
          >
            <History size={12} />
            History
            <span className="tabular-nums text-faint">({track.reached.length})</span>
            <ChevronDown
              size={12}
              className={`transition-transform ${historyOpen ? "rotate-180" : ""}`}
            />
          </button>
          {historyOpen && (
            <ol id={historyId} className="mt-1 max-h-56 space-y-1 overflow-y-auto pr-1">
              {track.reached.map((m) => {
                const t = milestoneTier(m.tier);
                return (
                  <li
                    key={m.threshold}
                    className="flex items-center gap-2 rounded-md bg-ink-800/60 px-2 py-1.5"
                  >
                    {m.icon_url ? (
                      <img src={imgUrl(m.icon_url)} onError={imgUrlFallback} alt="" className="h-6 w-6 shrink-0 rounded" />
                    ) : (
                      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded bg-ink-700 text-faint">
                        <Trophy size={12} />
                      </span>
                    )}
                    <span className="w-10 shrink-0 text-right text-xs font-bold tabular-nums text-slate-100">
                      {m.threshold.toLocaleString()}
                    </span>
                    <span
                      className={`shrink-0 rounded border px-1 py-0.5 text-[9px] font-semibold uppercase ${t.pill} ${t.text}`}
                    >
                      {t.label}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[11px] text-muted">
                      {m.achievement_name
                        ? `${m.achievement_name} · ${m.game_name}`
                        : m.game_name ?? "milestone passed"}
                    </span>
                    {fmtDate(m.reached_at) && (
                      <span className="shrink-0 text-[10px] text-faint">{fmtDate(m.reached_at)}</span>
                    )}
                    <span className={`shrink-0 text-[10px] font-semibold tabular-nums ${t.text}`}>
                      +{m.points.toLocaleString()}
                    </span>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
      {/* The whole card opens the Achievements page, but as a separate
          absolutely-positioned button rather than a click handler (or
          role="button") on the card itself: a button role would flatten the
          milestone numbers into one opaque accessible name, and a nested
          History button inside it would be invalid. Last in the DOM so it
          paints above the card's text; the History block above it re-raises
          itself with z-20 so it keeps its own clicks. */}
      <button
        type="button"
        onClick={onOpenAchievements}
        aria-label={`Open ${label.toLowerCase()} in Achievements`}
        title="Open in Achievements"
        className="absolute inset-0 rounded-card outline-none transition hover:ring-1 hover:ring-accent/25 focus-visible:ring-2 focus-visible:ring-accent/70"
      />
    </Surface>
  );
}

export type MilestoneTracksProps = {
  milestones: MilestonesResponse;
  onOpenAchievements: () => void;
};

export function MilestoneTracks({ milestones, onOpenAchievements }: MilestoneTracksProps) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <MilestoneTrackCard
        label="Achievement milestones"
        unit={(n) => (n === 1 ? "achievement" : "achievements")}
        icon={<Medal size={13} />}
        track={milestones.achievements}
        onOpenAchievements={onOpenAchievements}
      />
      <MilestoneTrackCard
        label="Mastered-game milestones"
        unit={(n) => (n === 1 ? "game mastered" : "games mastered")}
        icon={<Crown size={13} />}
        track={milestones.mastered}
        onOpenAchievements={onOpenAchievements}
      />
    </div>
  );
}
