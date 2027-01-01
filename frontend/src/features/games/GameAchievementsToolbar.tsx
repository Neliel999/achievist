import { DownloadCloud, RefreshCw, Search } from "lucide-react";
import { SORTS, type SortKey, type StatusFilter } from "./gameDetailViewModel";

export function GameAchievementsToolbar({
  search,
  onSearchChange,
  status,
  onStatusChange,
  sort,
  onSortChange,
  canRefreshGuides,
  onRefreshGuides,
  refreshing,
  canImportCatalog,
  onImportCatalog,
  importing,
}: {
  search: string;
  onSearchChange: (value: string) => void;
  status: StatusFilter;
  onStatusChange: (status: StatusFilter) => void;
  sort: SortKey;
  onSortChange: (sort: SortKey) => void;
  canRefreshGuides: boolean;
  onRefreshGuides: () => void;
  refreshing: boolean;
  canImportCatalog: boolean;
  onImportCatalog: () => void;
  importing: boolean;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      <div className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 backdrop-blur-sm">
        <Search size={14} className="flex-shrink-0 text-faint" />
        <input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search achievements…"
          className="w-full min-w-0 bg-transparent text-sm text-slate-100 outline-none placeholder:text-faint"
        />
      </div>
      <select
        value={status}
        onChange={(e) => onStatusChange(e.target.value as StatusFilter)}
        className="rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-slate-200 outline-none backdrop-blur-sm"
      >
        <option value="all">All achievements</option>
        <option value="unlocked">Unlocked</option>
        <option value="locked">Locked</option>
      </select>
      <select
        value={sort}
        onChange={(e) => onSortChange(e.target.value as SortKey)}
        className="rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-slate-200 outline-none backdrop-blur-sm"
      >
        {SORTS.map((s) => (
          <option key={s.key} value={s.key}>{s.label}</option>
        ))}
      </select>
      {canRefreshGuides && (
        <button
          onClick={onRefreshGuides}
          disabled={refreshing}
          title="Re-check achievement guide links"
          className="inline-flex items-center gap-1.5 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-muted backdrop-blur-sm transition hover:text-slate-200 disabled:opacity-50"
        >
          <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
          Refresh guide links
        </button>
      )}
      {canImportCatalog && (
        <button
          onClick={onImportCatalog}
          disabled={importing}
          title="Fetch the full locked+unlocked catalog (with icons) from Exophase — for legacy Xbox 360 titles, Xbox's own API only ever confirms earned achievements"
          className="inline-flex items-center gap-1.5 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-muted backdrop-blur-sm transition hover:text-slate-200 disabled:opacity-50"
        >
          <DownloadCloud size={14} className={importing ? "animate-pulse" : ""} />
          Import full catalog
        </button>
      )}
    </div>
  );
}
