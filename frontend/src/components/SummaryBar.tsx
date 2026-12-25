import { useState } from "react";
import { Trophy, Gamepad2, Crown, Clock, Target, User, Pencil } from "lucide-react";
import type { Summary } from "../types";
import { fmtNum, fmtPlaytime } from "../lib/format";
import { platformLabel } from "../lib/platforms";
import { imgUrl, imgUrlFallback } from "../lib/imgUrl";
import { ApiError } from "../api";
import { useProfile } from "../hooks/useSummary";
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
 */
export function SummaryBar({ summary }: { summary: Summary }) {
  const [editing, setEditing] = useState(false);
  const profileQuery = useProfile();
  const profile = profileQuery.data;

  const totalPlaytime = summary.by_platform.reduce((acc, p) => acc + (p.total_playtime_minutes ?? 0), 0);
  const platforms = [...summary.by_platform].sort((a, b) => b.earned - a.earned);
  const MAX_PILLS = 5;
  const visiblePlatforms = platforms.slice(0, MAX_PILLS);
  const overflowPlatforms = platforms.slice(MAX_PILLS);

  return (
    <>
      <Surface variant="glass" className="p-3 sm:p-4">
        <div className="flex items-center gap-3 sm:gap-4">
          {profileQuery.isError ? (
            <div role="alert" className="text-sm text-red-300">
              {profileQuery.error instanceof ApiError
                ? profileQuery.error.message
                : "Could not load profile"}
            </div>
          ) : (
            <>
              <button
                onClick={() => setEditing(true)}
                className="group relative flex h-12 w-12 flex-shrink-0 items-center justify-center overflow-hidden rounded-full bg-gradient-to-br from-accent to-accent-violet p-[2px] text-muted shadow-glow sm:h-16 sm:w-16"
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
              <div className="min-w-0">
                <button
                  onClick={() => setEditing(true)}
                  className="group inline-flex items-center gap-1.5 text-lg font-bold text-slate-100 hover:text-slate-200"
                >
                  {profile?.display_name || "Player"}
                  <Pencil size={13} className="text-faint opacity-0 transition group-hover:opacity-100" />
                </button>
              </div>
            </>
          )}
        </div>

        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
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

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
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
        <ProfileEditModal profile={profile} onClose={() => setEditing(false)} />
      )}
    </>
  );
}
