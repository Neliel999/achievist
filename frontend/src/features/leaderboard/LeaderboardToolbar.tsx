import { platformLabel } from "../../lib/platforms";
import type { LeaderboardSort, LeaderboardWindow } from "./leaderboardModel";
import { SORT_LABEL, WINDOW_LABEL, selectClass } from "./leaderboardModel";

export type LeaderboardToolbarProps = {
  sort: LeaderboardSort;
  timeWindow: LeaderboardWindow;
  platform: string;
  availablePlatforms: string[];
  onSortChange: (value: LeaderboardSort) => void;
  onWindowChange: (value: LeaderboardWindow) => void;
  onPlatformChange: (value: string) => void;
};

export function LeaderboardToolbar({
  sort,
  timeWindow,
  platform,
  availablePlatforms,
  onSortChange,
  onWindowChange,
  onPlatformChange,
}: LeaderboardToolbarProps) {
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="text-lg font-semibold text-slate-100">Leaderboard</div>
        <div className="flex flex-wrap items-center gap-2">
          <select value={sort} onChange={(e) => onSortChange(e.target.value as LeaderboardSort)} className={selectClass}>
            {(Object.keys(SORT_LABEL) as LeaderboardSort[]).map((k) => (
              <option key={k} value={k}>Sort: {SORT_LABEL[k]}</option>
            ))}
          </select>
          <select value={timeWindow} onChange={(e) => onWindowChange(e.target.value as LeaderboardWindow)} className={selectClass}>
            {(Object.keys(WINDOW_LABEL) as LeaderboardWindow[]).map((k) => (
              <option key={k} value={k}>{WINDOW_LABEL[k]}</option>
            ))}
          </select>
          <select value={platform} onChange={(e) => onPlatformChange(e.target.value)} className={selectClass}>
            <option value="">All platforms</option>
            {availablePlatforms.map((p) => (
              <option key={p} value={p}>{platformLabel(p)}</option>
            ))}
          </select>
        </div>
      </div>
      <p className="mb-5 text-sm text-muted">
        Achievist Points weight each unlock by how rare it is (Legendary unlocks are worth far more
        than common ones), so it stays fair across platforms and games, plus an award for every
        landmark passed — your 1,000th achievement, your 10th mastered game. The Milestone Points on
        each row are the share of that total which came from landmarks. Only family members who've
        opted in to sharing are shown here — you always see your own row.
        {timeWindow !== "all" &&
          " Games played/completed and Milestone Points always reflect all-time. A time window scores" +
            " only the unlocks earned inside it, so milestone awards sit that one out."}
      </p>
    </>
  );
}
