import { Search, List, LayoutGrid, ListChecks, Lightbulb } from "lucide-react";
import { Segmented } from "../../components/ui";
import { platformLabel, psnConsoleLabel } from "../../lib/platforms";
import type { ViewMode } from "./useGamesFilters";

const SORTS = [
  { key: "recent", label: "Recent" },
  { key: "completion", label: "Completion" },
  { key: "playtime", label: "Playtime" },
  { key: "name", label: "Name" },
  { key: "fastest", label: "Fastest to 100%" },
];

const COMPLETIONS = [
  { key: "", label: "All" },
  { key: "in_progress", label: "In progress" },
  { key: "completed", label: "Completed" },
  { key: "not_started", label: "Not started" },
];

export type GamesToolbarProps = {
  sort: string;
  completion: string;
  platform: string;
  consoleFilter: string;
  search: string;
  view: ViewMode;
  selecting: boolean;
  suggestionCount: number;
  platforms: string[];
  psnConsoles: string[];
  onSortChange: (value: string) => void;
  onCompletionChange: (value: string) => void;
  onPlatformChange: (value: string) => void;
  onConsoleChange: (value: string) => void;
  onSearchChange: (value: string) => void;
  onViewChange: (value: ViewMode) => void;
  onToggleSelecting: () => void;
  onShowSuggestions: () => void;
};

export function GamesToolbar({
  sort,
  completion,
  platform,
  consoleFilter,
  search,
  view,
  selecting,
  suggestionCount,
  platforms,
  psnConsoles,
  onSortChange,
  onCompletionChange,
  onPlatformChange,
  onConsoleChange,
  onSearchChange,
  onViewChange,
  onToggleSelecting,
  onShowSuggestions,
}: GamesToolbarProps) {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <Segmented
        label="Sort games"
        className="max-w-full overflow-x-auto"
        options={SORTS.map((s) => ({ value: s.key, label: s.label }))}
        value={sort}
        onChange={onSortChange}
      />

      <select
        value={completion}
        onChange={(e) => onCompletionChange(e.target.value)}
        className="rounded-lg border border-line bg-ink-850 px-3 py-2 text-sm text-slate-200 outline-none"
      >
        {COMPLETIONS.map((c) => (
          <option key={c.key} value={c.key}>{c.label}</option>
        ))}
      </select>

      <select
        value={platform}
        onChange={(e) => onPlatformChange(e.target.value)}
        className="rounded-lg border border-line bg-ink-850 px-3 py-2 text-sm text-slate-200 outline-none"
      >
        <option value="">All platforms</option>
        {platforms.map((p) => (
          <option key={p} value={p}>{platformLabel(p)}</option>
        ))}
      </select>

      {platform === "psn" && (
        <select
          value={consoleFilter}
          onChange={(e) => onConsoleChange(e.target.value)}
          className="rounded-lg border border-line bg-ink-850 px-3 py-2 text-sm text-slate-200 outline-none"
        >
          <option value="">All consoles</option>
          {psnConsoles.map((c) => (
            <option key={c} value={c}>{psnConsoleLabel(c)}</option>
          ))}
        </select>
      )}

      <div className="flex w-full items-center gap-2 rounded-lg border border-line bg-ink-850 px-3 py-2 sm:ml-auto sm:w-auto">
        <Search size={15} className="text-faint" />
        <input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search games…"
          className="w-full bg-transparent text-sm text-slate-100 outline-none placeholder:text-faint sm:w-44"
        />
      </div>

      <Segmented
        label="View"
        value={view}
        onChange={onViewChange}
        options={[
          {
            value: "list",
            label: (
              <>
                <List size={16} aria-hidden="true" />
                <span className="sr-only">List view</span>
              </>
            ),
          },
          {
            value: "grid",
            label: (
              <>
                <LayoutGrid size={16} aria-hidden="true" />
                <span className="sr-only">Grid view</span>
              </>
            ),
          },
        ]}
      />

      <div className="flex rounded-lg border border-line bg-ink-850 p-1">
        <button
          onClick={onToggleSelecting}
          title={selecting ? "Stop selecting" : "Group games"}
          aria-pressed={selecting}
          className={`rounded-md p-1.5 transition ${selecting ? "bg-ink-700 text-slate-100" : "text-muted hover:text-slate-200"}`}
        >
          <ListChecks size={16} />
        </button>
      </div>

      {suggestionCount > 0 && (
        <button
          type="button"
          onClick={onShowSuggestions}
          className="inline-flex items-center gap-1.5 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm font-medium text-warn transition hover:bg-warn/20"
        >
          <Lightbulb size={15} />
          {suggestionCount} {suggestionCount === 1 ? "suggestion" : "suggestions"}
        </button>
      )}
    </div>
  );
}
