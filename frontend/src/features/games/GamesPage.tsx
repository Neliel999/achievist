import { useState } from "react";
import { Gamepad2 } from "lucide-react";
import { usePageTransition } from "../../lib/motion";
import { GroupingSuggestionsModal } from "./GroupingSuggestionsModal";
import { useDeckCollapse } from "./useDeckCollapse";
import { useGameGrouping } from "./useGameGrouping";
import { useGamesLibrary } from "./useGamesLibrary";
import { useGamesFilters } from "./useGamesFilters";
import { useGamesScrollRestore } from "./useGamesScrollRestore";
import { useInfiniteScroll } from "./useInfiniteScroll";
import { GamesToolbar } from "./GamesToolbar";
import { GamesGrid } from "./GamesGrid";
import { GamesList } from "./GamesList";
import { Button } from "../../components/ui";
import type { Summary } from "../../types";
export function GamesPage({ summary }: { summary: Summary | null }) {
  const { sort, platform, console: consoleFilter, completion, search, view, expandedDeck, filterParams, filterKey, updateParam } = useGamesFilters();
  const { gamesQuery, games, total, loading, initialLoading, hasMore, gamesError, suggestions, hasAnyAccount, platforms, psnConsoles } =
    useGamesLibrary(filterParams, summary);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const flipTransition = usePageTransition();
  const grouping = useGameGrouping({ onStart: () => updateParam("deck", "") });
  useDeckCollapse(expandedDeck, () => updateParam("deck", ""));
  const sentinelRef = useInfiniteScroll({ hasMore, loading, isError: gamesQuery.isError, fetchNextPage: gamesQuery.fetchNextPage });
  const saveScroll = useGamesScrollRestore({
    filterKey, gameCount: games.length, loading, initialLoading, hasMore, isError: gamesQuery.isError, fetchNextPage: gamesQuery.fetchNextPage,
  });

  return (
    <div>
      <GamesToolbar
        sort={sort}
        completion={completion}
        platform={platform}
        consoleFilter={consoleFilter}
        search={search}
        view={view}
        selecting={grouping.selecting}
        suggestionCount={suggestions.length}
        platforms={platforms}
        psnConsoles={psnConsoles}
        onSortChange={(v) => updateParam("sort", v)}
        onCompletionChange={(v) => updateParam("completion", v)}
        onPlatformChange={(v) => {
          updateParam("platform", v);
          if (v !== "psn") updateParam("console", "");
        }}
        onConsoleChange={(v) => updateParam("console", v)}
        onSearchChange={(v) => updateParam("search", v)}
        onViewChange={(v) => updateParam("view", v)}
        onToggleSelecting={grouping.toggleSelecting}
        onShowSuggestions={() => setShowSuggestions(true)}
      />

      {gamesQuery.isError && (
        <div
          role="alert"
          className="mb-3 flex items-center justify-between gap-3 rounded-lg border border-red-900/50 bg-red-950/30 px-3 py-2 text-sm text-red-400"
        >
          <span className="break-words">{gamesError}</span>
          <Button variant="ghost" onClick={() => void gamesQuery.refetch()}>
            Retry
          </Button>
        </div>
      )}

      {showSuggestions && <GroupingSuggestionsModal onClose={() => setShowSuggestions(false)} />}

      {grouping.selecting && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-line bg-ink-850 px-3 py-2 text-sm text-slate-200">
          <span className="mr-1 text-muted">{grouping.selected.size} selected</span>
          <button
            type="button"
            disabled={grouping.selected.size < 2}
            onClick={() => grouping.applyGrouping("group")}
            className="rounded-md bg-accent/20 px-3 py-1 font-medium text-accent transition hover:bg-accent/30 disabled:opacity-50"
          >
            Group selected
          </button>
          <button
            type="button"
            disabled={grouping.selected.size < 1}
            onClick={() => grouping.applyGrouping("ungroup")}
            className="rounded-md px-3 py-1 font-medium text-muted transition hover:bg-ink-700 hover:text-slate-200 disabled:opacity-50"
          >
            Ungroup selected
          </button>
          <button
            type="button"
            onClick={grouping.exitSelecting}
            className="rounded-md px-3 py-1 font-medium text-muted transition hover:bg-ink-700 hover:text-slate-200"
          >
            Cancel
          </button>
        </div>
      )}

      <div className="mb-3 text-xs uppercase tracking-wide text-faint">
        {total.toLocaleString()} {total === 1 ? "game" : "games"}
      </div>

      {view === "grid" ? (
        <GamesGrid
          games={games}
          initialLoading={initialLoading}
          expandedDeck={expandedDeck}
          selecting={grouping.selecting}
          showRemaining={sort === "fastest"}
          flipTransition={flipTransition}
          isSelected={grouping.isSelected}
          onExpandDeck={(id) => updateParam("deck", String(id))}
          onCollapseDeck={() => updateParam("deck", "")}
          onOpen={saveScroll}
          onToggleSelect={grouping.toggleSelected}
        />
      ) : (
        <GamesList
          games={games}
          initialLoading={initialLoading}
          selecting={grouping.selecting}
          showRemaining={sort === "fastest"}
          flipTransition={flipTransition}
          isSelected={grouping.isSelected}
          onOpen={saveScroll}
          onToggleSelect={grouping.toggleSelected}
        />
      )}

      {!initialLoading && games.length === 0 && !loading && !gamesQuery.isError && (
        <div className="py-16 text-center">
          <Gamepad2 size={32} className="mx-auto mb-3 text-faint" />
          {hasAnyAccount === false ? (
            <>
              <div className="text-muted">No accounts connected yet.</div>
              <div className="mt-1 text-sm text-faint">Head to the Accounts tab to connect a platform.</div>
            </>
          ) : (
            <div className="text-muted">No games match your filters.</div>
          )}
        </div>
      )}

      {/* infinite-scroll sentinel + loading indicator */}
      {hasMore && <div ref={sentinelRef} className="h-1" />}
      {loading && !initialLoading && games.length > 0 && (
        <div className="mt-6 text-center text-sm text-muted">Loading…</div>
      )}
    </div>
  );
}
