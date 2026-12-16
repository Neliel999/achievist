import { useEffect, useState } from "react";
import { Trophy, Gamepad2, Crown, Clock, Target, User, Pencil } from "lucide-react";
import type { Profile, Summary } from "../types";
import { fmtNum, fmtPlaytime } from "../lib/format";
import { platformLabel } from "../lib/platforms";
import { imgUrl, imgUrlFallback } from "../lib/imgUrl";
import { api } from "../api";
import { ProfileEditModal } from "./ProfileEditModal";
import { ProgressBar, StatTile, Surface, Tag } from "./ui";

/**
 * The profile header: avatar + name, then the account's headline numbers as
 * tiles (same StatTile language as the game-detail hero, so the whole app
 * speaks one visual dialect), then one chip per platform with its own mini
 * progress bar. The completion tile has no ring on purpose: its value already
 * is the percentage, and at two columns on a phone the 44px ring squeezed the
 * text column until the label clipped. The game-detail hero keeps the ring,
 * because there the value is earned/total and the ring is the only place the
 * percentage appears.
 *
 * Below sm the whole banner condenses to a ~56px strip: avatar, name and the
 * two numbers a phone user actually checks (completion, earned trophies). Five
 * tiles plus a pill row cost a third of the first screenful, which is exactly
 * what issue #75 is about — but the full versions stay in the DOM behind
 * `hidden sm:grid` / `sm:flex` rather than a conditional render, so there is
 * only ever one variant in the accessibility tree and a resize across the
 * breakpoint does not remount anything.
 */
export function SummaryBar({ summary }: { summary: Summary }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    api.profile()
      .then(setProfile)
      .catch(() => setProfile({ display_name: null, avatar_url: null, background_url: null, share_stats: false }));
  }, []);

  const totalPlaytime = summary.by_platform.reduce((acc, p) => acc + (p.total_playtime_minutes ?? 0), 0);
  const platforms = [...summary.by_platform].sort((a, b) => b.earned - a.earned);
  const MAX_PILLS = 5;
  const visiblePlatforms = platforms.slice(0, MAX_PILLS);
  const overflowPlatforms = platforms.slice(MAX_PILLS);

  return (
    <>
      <Surface variant="glass" className="p-1.5 sm:p-4">
        <div className="flex items-center gap-3 sm:gap-4">
          <button
            onClick={() => setEditing(true)}
            className="group relative flex h-11 w-11 flex-shrink-0 items-center justify-center overflow-hidden rounded-full bg-gradient-to-br from-accent to-accent-violet p-[2px] text-muted shadow-glow sm:h-16 sm:w-16"
            title="Edit profile"
          >
            {profile?.avatar_url ? (
              <img src={imgUrl(profile.avatar_url)} onError={imgUrlFallback} alt="" className="h-full w-full rounded-full object-cover" />
            ) : (
              <span className="flex h-full w-full items-center justify-center rounded-full bg-ink-800">
                <User size={24} className="sm:hidden" />
                <User size={30} className="hidden sm:block" />
              </span>
            )}
            <span className="absolute inset-[2px] hidden items-center justify-center rounded-full bg-black/50 group-hover:flex">
              <Pencil size={16} className="text-slate-100" />
            </span>
          </button>
          <div className="min-w-0 flex-1">
            <button
              onClick={() => setEditing(true)}
              className="group inline-flex max-w-full items-center gap-1.5 text-lg font-bold text-slate-100 hover:text-slate-200"
            >
              {/* truncate: a long display name is the one thing in the strip
                  that can outgrow 390px, and an overflow here scrolls the
                  whole page sideways. */}
              <span className="truncate">{profile?.display_name || "Player"}</span>
              <Pencil size={13} className="shrink-0 text-faint opacity-0 transition group-hover:opacity-100" />
            </button>
          </div>
          {/* The strip's two stats: same numbers as the Completion and
              Achievements tiles, one line each, tone-matched to them. Labels
              are text-muted, not text-faint: at 10px faint is ~2.7:1, under
              WCAG AA (the tiles' label colour is a pre-existing call in ui.tsx
              and stays as it is). */}
          <div data-testid="summary-strip-stats" className="ml-auto flex shrink-0 items-center gap-3 sm:hidden">
            <div className="text-right leading-tight">
              <div className="text-sm font-bold tabular-nums text-good">{Math.round(summary.overall_pct)}%</div>
              <div className="text-[10px] uppercase tracking-wide text-muted">Completion</div>
            </div>
            <div className="text-right leading-tight">
              <div className="text-sm font-bold tabular-nums text-slate-100">{fmtNum(summary.total_earned)}</div>
              <div className="text-[10px] uppercase tracking-wide text-muted">Achievements</div>
            </div>
          </div>
        </div>

        <div className="mt-3 hidden grid-cols-2 gap-2 sm:grid sm:grid-cols-3 xl:grid-cols-5">
          <StatTile
            label="Completion"
            tone="good"
            icon={<Target size={18} />}
            value={`${Math.round(summary.overall_pct)}%`}
          />
          <StatTile label="Achievements" tone="accent" icon={<Trophy size={18} />} value={fmtNum(summary.total_earned)} />
          <StatTile label="Games" tone="accent" icon={<Gamepad2 size={18} />} value={fmtNum(summary.total_games)} />
          <StatTile label="Perfect games" tone="warn" icon={<Crown size={18} />} value={fmtNum(summary.perfect_games)} />
          <StatTile
            label="Playtime"
            tone="accent"
            icon={<Clock size={18} />}
            value={fmtPlaytime(totalPlaytime) ?? "0h"}
            className="col-span-2 sm:col-span-1"
          />
        </div>

        <div className="mt-3 hidden flex-wrap items-center gap-1.5 sm:flex">
          {visiblePlatforms.map((p) => (
            <Tag
              key={p.platform}
              className={`relative overflow-hidden border border-line bg-ink-800 pb-1.5 text-muted ${
                p.earned === 0 ? "opacity-45" : ""
              }`}
              title={`${platformLabel(p.platform)} — ${fmtNum(p.earned)} earned, ${Math.round(p.pct)}% complete`}
            >
              {platformLabel(p.platform)}{" "}
              <span className="text-faint tabular-nums">{fmtNum(p.earned)}</span>
              <ProgressBar pct={p.pct} className="absolute bottom-0 left-0 h-0.5 w-full" />
            </Tag>
          ))}
          {overflowPlatforms.length > 0 && (
            <span
              className="px-1 text-[11px] text-faint"
              title={overflowPlatforms
                .map((p) => `${platformLabel(p.platform)} — ${fmtNum(p.earned)} earned, ${Math.round(p.pct)}%`)
                .join(", ")}
            >
              +{overflowPlatforms.length} more
            </span>
          )}
        </div>
      </Surface>

      {editing && profile && (
        <ProfileEditModal profile={profile} onClose={() => setEditing(false)} onSaved={setProfile} />
      )}
    </>
  );
}
