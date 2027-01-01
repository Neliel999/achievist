import { Crown, Medal, Trophy, Gamepad2, CheckCircle2 } from "lucide-react";
import { Surface } from "../../components/ui";
import { fmtNum } from "../../lib/format";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import type { LeaderboardEntry } from "../../types";
import type { LeaderboardSort } from "./leaderboardModel";
import { RANK_STYLE, SORT_LABEL } from "./leaderboardModel";

export function RankBadge({ rank }: { rank: number }) {
  if (rank < 3) {
    return (
      <div
        className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full border text-sm font-bold ${RANK_STYLE[rank]}`}
      >
        <Crown size={16} />
      </div>
    );
  }
  return (
    <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full border border-line bg-ink-800 text-sm font-bold text-muted">
      {rank + 1}
    </div>
  );
}

function Row({ entry, rank, highlight }: { entry: LeaderboardEntry; rank: number; highlight: LeaderboardSort }) {
  const headline: Record<LeaderboardSort, string> = {
    achievist_points: fmtNum(entry.achievist_points),
    milestone_points: fmtNum(entry.milestone_points),
    achievements_unlocked: fmtNum(entry.achievements_unlocked),
    games_completed: fmtNum(entry.games_completed),
    games_played: fmtNum(entry.games_played),
  };
  return (
    <Surface className="flex items-center gap-3 p-3.5 sm:p-4">
      <RankBadge rank={rank} />
      <div className="flex h-10 w-10 flex-shrink-0 items-center justify-center overflow-hidden rounded-full bg-ink-700 text-muted">
        {entry.avatar_url ? (
          <img src={imgUrl(entry.avatar_url)} onError={imgUrlFallback} alt="" className="h-full w-full object-cover" />
        ) : (
          <Medal size={18} />
        )}
      </div>
      <div className="min-w-0 flex-1">
        <div className="truncate font-semibold text-slate-100">
          {entry.display_name || entry.username}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          <span className="inline-flex items-center gap-1">
            <Trophy size={12} /> {fmtNum(entry.achievements_unlocked)} unlocked
          </span>
          <span className="inline-flex items-center gap-1">
            <Gamepad2 size={12} /> {fmtNum(entry.games_played)} games
          </span>
          <span className="inline-flex items-center gap-1">
            <CheckCircle2 size={12} /> {fmtNum(entry.games_completed)} completed
          </span>
          <span className="inline-flex items-center gap-1">
            <Medal size={12} /> {fmtNum(entry.milestone_points)} milestone pts
          </span>
        </div>
      </div>
      <div className="flex-shrink-0 text-right">
        <div className="text-xl font-bold tabular-nums text-slate-100">{headline[highlight]}</div>
        <div className="text-[10px] uppercase tracking-wide text-faint">
          {highlight === "achievist_points"
            ? "Achievist Pts"
            : highlight === "milestone_points"
              ? "Milestone Pts"
              : SORT_LABEL[highlight]}
        </div>
      </div>
    </Surface>
  );
}

export type LeaderboardRowsProps = {
  entries: LeaderboardEntry[];
  highlight: LeaderboardSort;
  youShare: boolean;
};

export function LeaderboardRows({ entries, highlight, youShare }: LeaderboardRowsProps) {
  return (
    <>
      {!youShare ? (
        <Surface variant="accent" className="mb-5 px-4 py-3 text-sm text-slate-200">
          You're not sharing your stats yet — turn on <strong>Compare achievements with family</strong>{" "}
          from your profile (click your avatar above) so you show up for everyone else too.
        </Surface>
      ) : null}
      {entries.length === 0 ? (
        <Surface className="p-6 text-center text-sm text-muted">
          No data yet — connect and sync a platform to get on the board.
        </Surface>
      ) : (
        <div className="space-y-2.5">
          {entries.map((e, i) => (
            <Row key={e.user_id} entry={e} rank={i} highlight={highlight} />
          ))}
        </div>
      )}
    </>
  );
}
