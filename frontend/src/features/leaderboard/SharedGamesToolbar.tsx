import { Search, Swords } from "lucide-react";
import { platformLabel } from "../../lib/platforms";
import type { SharedGamesSort } from "./leaderboardModel";
import { SHARED_SORT_LABEL, selectClass } from "./leaderboardModel";

export type SharedGamesToolbarProps = {
  search: string;
  sort: SharedGamesSort;
  platform: string;
  availablePlatforms: string[];
  onSearchChange: (value: string) => void;
  onSortChange: (value: SharedGamesSort) => void;
  onPlatformChange: (value: string) => void;
};

export function SharedGamesToolbar({
  search,
  sort,
  platform,
  availablePlatforms,
  onSearchChange,
  onSortChange,
  onPlatformChange,
}: SharedGamesToolbarProps) {
  return (
    <>
      <div className="mb-2 mt-8 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-lg font-semibold text-slate-100">
          <Swords size={18} className="text-accent" />
          Games in Common
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search size={13} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-faint" />
            <input
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search games…"
              className="rounded-lg border border-line bg-ink-800 py-1 pl-7 pr-2 text-xs text-slate-200 placeholder:text-faint"
            />
          </div>
          <select value={sort} onChange={(e) => onSortChange(e.target.value as SharedGamesSort)} className={selectClass}>
            {(Object.keys(SHARED_SORT_LABEL) as SharedGamesSort[]).map((k) => (
              <option key={k} value={k}>Sort: {SHARED_SORT_LABEL[k]}</option>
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
        Games two or more of you own, with who's furthest ahead on each.
      </p>
    </>
  );
}
