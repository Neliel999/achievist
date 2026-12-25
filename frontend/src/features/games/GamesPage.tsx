import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { LayoutGroup, motion } from "motion/react";
import { Search, List, LayoutGrid, Gamepad2, ListChecks, Lightbulb } from "lucide-react";
import { ApiError } from "../../api";
import type { GamesQuery } from "../../api";
import { useDebounce } from "../../hooks/useDebounce";
import { usePageTransition } from "../../lib/motion";
import { useToast } from "../../lib/toast";
import { useAccounts } from "../accounts/hooks";
import { GroupingSuggestionsModal } from "./GroupingSuggestionsModal";
import { useGroupGames, useGames, useGroupingSuggestions, usePsnConsoles, useUngroupGames } from "./hooks";
import type { Game, LibraryItem, Summary } from "../../types";
import { GameCard } from "./GameCard";
import { GameRow } from "./GameRow";
import { GameDeckCard } from "./GameDeckCard";
import { GameCardSkeleton, GameRowSkeleton } from "../../components/Skeleton";
import { Button, Segmented } from "../../components/ui";
import { platformLabel, psnConsoleLabel } from "../../lib/platforms";

// Scroll position + how many items were loaded when we left, so returning via
// back/forward can reload enough pages before restoring the scroll offset —
// restoring Y on a freshly-mounted, mostly-empty infinite-scroll list is a
// no-op otherwise. Keyed by the filter query string so a different filter
// combination doesn't restore into a scroll position that no longer matches.
const SCROLL_KEY = "pantheon.gamesScroll";

type ViewMode = "grid" | "list";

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

const PAGE_SIZE = 24;

function itemKey(item: LibraryItem): string {
  return item.type === "deck" ? `deck-${item.canonical_game_id}` : `game-${item.platform_game_id}`;
}
function memberIds(item: LibraryItem): number[] {
  return item.type === "deck" ? item.members.map((m) => m.platform_game_id) : [item.platform_game_id];
}

export function GamesPage({ summary }: { summary: Summary | null }) {
  const [paging, setPaging] = useState<{ paramsKey: string; page: number }>({
    paramsKey: "",
    page: 1,
  });
  const [loaded, setLoaded] = useState<{
    paramsKey: string;
    pages: LibraryItem[][];
    total: number;
  }>({ paramsKey: "", pages: [], total: 0 });

  const [view, setView] = useState<ViewMode>(
    () => (localStorage.getItem("pantheon.view") as ViewMode) || "grid",
  );

  function changeView(v: ViewMode) {
    setView(v);
    localStorage.setItem("pantheon.view", v);
  }

  // Filters live in the URL (via `replace`, so filter tweaks don't spam
  // browser history) so that navigating to a game and hitting Back lands
  // back on this same history entry with its query string intact.
  const [searchParams, setSearchParams] = useSearchParams();
  const sort = searchParams.get("sort") || "recent";
  const platform = searchParams.get("platform") || "";
  const consoleFilter = searchParams.get("console") || "";
  const completion = searchParams.get("completion") || "";
  const search = searchParams.get("search") || "";
  const searchDebounced = useDebounce(search, 300);
  // The deck whose per-platform cards are fanned out, from ?deck=<canonical id>.
  const deckParam = searchParams.get("deck");
  const expandedDeck = deckParam ? Number(deckParam) : null;

  const filterParams: GamesQuery = {
    sort,
    platform: platform || undefined,
    console: platform === "psn" ? consoleFilter || undefined : undefined,
    completion: completion || undefined,
    search: searchDebounced || undefined,
  };
  const paramsKey = JSON.stringify(filterParams);
  const page = paging.paramsKey === paramsKey ? paging.page : 1;
  const gamesQuery = useGames({ ...filterParams, page, page_size: PAGE_SIZE });
  const accountsQuery = useAccounts();
  const psnConsolesQuery = usePsnConsoles(platform === "psn");
  const suggestionsQuery = useGroupingSuggestions();
  const groupGames = useGroupGames();
  const ungroupGames = useUngroupGames();
  const suggestions = suggestionsQuery.data?.suggestions ?? [];

  useEffect(() => {
    const data = gamesQuery.data;
    if (!data) return;
    setLoaded((prev) => {
      if (data.page === 1) {
        return { paramsKey, pages: [data.games], total: data.total };
      }
      const pages = prev.paramsKey === paramsKey ? prev.pages.slice(0, data.page - 1) : [];
      pages[data.page - 1] = data.games;
      return { paramsKey, pages, total: data.total };
    });
  }, [gamesQuery.data, paramsKey]);

  const { games, total } = useMemo(() => {
    const pages = loaded.paramsKey === paramsKey || gamesQuery.isPending ? [...loaded.pages] : [];
    let total = loaded.paramsKey === paramsKey || gamesQuery.isPending ? loaded.total : 0;
    if (gamesQuery.data) {
      if (gamesQuery.data.page === 1) pages.length = 0;
      pages[gamesQuery.data.page - 1] = gamesQuery.data.games;
      total = gamesQuery.data.total;
    }
    const seen = new Set<string>();
    const merged: LibraryItem[] = [];
    for (const pageItems of pages) {
      if (!pageItems) continue;
      for (const item of pageItems) {
        const key = itemKey(item);
        if (seen.has(key)) continue;
        seen.add(key);
        merged.push(item);
      }
    }
    return { games: merged, total };
  }, [loaded, paramsKey, gamesQuery.isPending, gamesQuery.data]);
  const loading = gamesQuery.isFetching;
  const initialLoading = gamesQuery.isPending && games.length === 0;
  const hasMore = games.length < total;
  const gamesError = gamesQuery.error
    ? gamesQuery.error instanceof ApiError
      ? gamesQuery.error.message
      : "Couldn't load games."
    : null;
  // A click anywhere outside the expanded deck's wrapper (marked with
  // data-deck-expanded) collapses the deck (clears ?deck=), not just a click
  // on the front card. Data attribute instead of a ref so it works on the
  // motion.div wrapper regardless of ref forwarding. It has to be "click", not
  // "pointerdown": on a touch screen a scroll gesture begins with a
  // pointerdown, so the press that scrolled the page away also collapsed the
  // fan that had just been expanded. A scroll never fires click.
  useEffect(() => {
    if (expandedDeck === null) return;
    const onClick = (e: MouseEvent) => {
      const t = e.target as Element | null;
      if (t && t.closest("[data-deck-expanded]")) return;
      updateParam("deck", "");
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, [expandedDeck]);

  // FLIP transition for card reordering (sort changes) and the sort pill;
  // zeroed under reduced motion via usePageTransition.
  const flipTransition = usePageTransition();
  // Grouping mode: cards are selected instead of opened, then grouped or
  // ungrouped in one go. A deck's front card stands for all of its members.
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const toast = useToast();
  // Entries the backend suspects are the same game; offered, never applied.
  const [showSuggestions, setShowSuggestions] = useState(false);

  function updateParam(key: string, value: string) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  }

  const isSelected = (item: LibraryItem) => memberIds(item).every((id) => selected.has(id));

  function toggleSelected(item: LibraryItem) {
    const ids = memberIds(item);
    setSelected((prev) => {
      const next = new Set(prev);
      const allIn = ids.every((id) => next.has(id));
      ids.forEach((id) => (allIn ? next.delete(id) : next.add(id)));
      return next;
    });
  }

  function exitSelecting() {
    setSelecting(false);
    setSelected(new Set());
  }

  async function applyGrouping(action: "group" | "ungroup") {
    const ids = [...selected];
    try {
      if (action === "group") {
        await groupGames.mutateAsync(ids);
        toast.success(`Grouped ${ids.length} games`);
      } else {
        await ungroupGames.mutateAsync(ids);
        toast.success(`Ungrouped ${ids.length} ${ids.length === 1 ? "game" : "games"}`);
      }
      exitSelecting();
      setPaging({ paramsKey, page: 1 });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  }

  // Build the platform filter from connected accounts (so a newly added account
  // appears immediately), unioned with any platforms that already have games.
  const accountPlatforms = accountsQuery.data?.map((x) => x.platform) ?? [];
  const hasAnyAccount = accountsQuery.data
    ? accountsQuery.data.length > 0
    : accountsQuery.isError
      ? false
      : null;

  const platforms = Array.from(
    new Set([...(summary?.by_platform.map((p) => p.platform) ?? []), ...accountPlatforms]),
  );

  // Console filter options for PSN (PS5/PS4/PS Vita/PS3), from the user's games.
  const psnConsoles = psnConsolesQuery.data?.consoles ?? [];

  // Infinite scroll: auto-load the next page when the sentinel scrolls into view.
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || !hasMore || gamesQuery.isError) return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && !loading) {
          setPaging({ paramsKey, page: page + 1 });
        }
      },
      { rootMargin: "600px" },
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [hasMore, loading, page, paramsKey, gamesQuery.isError]);

  // Remember scroll position + how many games were loaded, so that coming
  // back via the browser's Back button (from a game detail page) can reload
  // enough pages before restoring the scroll offset, instead of restoring Y
  // on a freshly-mounted, mostly-empty list (a no-op). Only restores when the
  // filters match what they were when we left.
  //
  // Saved explicitly at the moment of navigating away (in saveScroll below),
  // not from an unmount-cleanup effect — by the time a route change actually
  // unmounts this page, the scroll position has often already reset to 0,
  // so that timing can't be trusted.
  const filterKey = searchParams.toString();
  const pendingRestore = useRef<{ scrollY: number; itemCount: number } | null>(null);

  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(SCROLL_KEY);
      if (raw) {
        const saved = JSON.parse(raw);
        if (saved.filterKey === filterKey && saved.itemCount > 0) {
          pendingRestore.current = { scrollY: saved.scrollY, itemCount: saved.itemCount };
        }
      }
    } catch {
      /* ignore */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    // Wait for the first page to actually land — `total` (and so `hasMore`)
    // defaults to 0 before that, which would otherwise look like "no more
    // pages" and abandon the restore before real data has arrived.
    if (initialLoading) return;
    const pending = pendingRestore.current;
    if (!pending || loading || gamesQuery.isError) return;
    if (games.length >= pending.itemCount || !hasMore) {
      requestAnimationFrame(() => window.scrollTo(0, pending.scrollY));
      pendingRestore.current = null;
      return;
    }
    setPaging({ paramsKey, page: page + 1 });
  }, [initialLoading, games.length, loading, hasMore, page, paramsKey, gamesQuery.isError]);

  // Cards navigate via real links now; this only preserves scroll position
  // for the back button (see pendingRestore above).
  function saveScroll() {
    try {
      sessionStorage.setItem(
        SCROLL_KEY,
        JSON.stringify({ filterKey, scrollY: window.scrollY, itemCount: games.length }),
      );
    } catch {
      /* ignore */
    }
  }

  return (
    <div>
      {/* toolbar */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Segmented
          label="Sort games"
          className="max-w-full overflow-x-auto"
          options={SORTS.map((s) => ({ value: s.key, label: s.label }))}
          value={sort}
          onChange={(v) => updateParam("sort", v)}
        />

        <select
          value={completion}
          onChange={(e) => updateParam("completion", e.target.value)}
          className="rounded-lg border border-line bg-ink-850 px-3 py-2 text-sm text-slate-200 outline-none"
        >
          {COMPLETIONS.map((c) => (
            <option key={c.key} value={c.key}>{c.label}</option>
          ))}
        </select>

        <select
          value={platform}
          onChange={(e) => {
            updateParam("platform", e.target.value);
            if (e.target.value !== "psn") updateParam("console", "");
          }}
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
            onChange={(e) => updateParam("console", e.target.value)}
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
            onChange={(e) => updateParam("search", e.target.value)}
            placeholder="Search games…"
            className="w-full bg-transparent text-sm text-slate-100 outline-none placeholder:text-faint sm:w-44"
          />
        </div>

        <Segmented
          label="View"
          value={view}
          onChange={changeView}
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
            onClick={() => {
              if (selecting) exitSelecting();
              else {
                updateParam("deck", "");
                setSelecting(true);
              }
            }}
            title={selecting ? "Stop selecting" : "Group games"}
            aria-pressed={selecting}
            className={`rounded-md p-1.5 transition ${selecting ? "bg-ink-700 text-slate-100" : "text-muted hover:text-slate-200"}`}
          >
            <ListChecks size={16} />
          </button>
        </div>

        {suggestions.length > 0 && (
          <button
            type="button"
            onClick={() => setShowSuggestions(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm font-medium text-warn transition hover:bg-warn/20"
          >
            <Lightbulb size={15} />
            {suggestions.length} {suggestions.length === 1 ? "suggestion" : "suggestions"}
          </button>
        )}
      </div>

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

      {showSuggestions && (
        <GroupingSuggestionsModal
          onClose={() => setShowSuggestions(false)}
          onGrouped={() => setPaging({ paramsKey, page: 1 })}
        />
      )}

      {selecting && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-line bg-ink-850 px-3 py-2 text-sm text-slate-200">
          <span className="mr-1 text-muted">{selected.size} selected</span>
          <button
            type="button"
            disabled={selected.size < 2}
            onClick={() => applyGrouping("group")}
            className="rounded-md bg-accent/20 px-3 py-1 font-medium text-accent transition hover:bg-accent/30 disabled:opacity-50"
          >
            Group selected
          </button>
          <button
            type="button"
            disabled={selected.size < 1}
            onClick={() => applyGrouping("ungroup")}
            className="rounded-md px-3 py-1 font-medium text-muted transition hover:bg-ink-700 hover:text-slate-200 disabled:opacity-50"
          >
            Ungroup selected
          </button>
          <button
            type="button"
            onClick={exitSelecting}
            className="rounded-md px-3 py-1 font-medium text-muted transition hover:bg-ink-700 hover:text-slate-200"
          >
            Cancel
          </button>
        </div>
      )}

      <div className="mb-3 text-xs uppercase tracking-wide text-faint">
        {total.toLocaleString()} {total === 1 ? "game" : "games"}
      </div>

      {/* games */}
      {initialLoading ? (
        <div className={view === "grid" ? "grid grid-cols-1 gap-3 lg:grid-cols-2" : "flex flex-col gap-1.5"}>
          {Array.from({ length: 8 }).map((_, i) =>
            view === "grid" ? <GameCardSkeleton key={i} /> : <GameRowSkeleton key={i} />,
          )}
        </div>
      ) : view === "grid" ? (
        <LayoutGroup>
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {games.map((item) => {
            const isExpanded = item.type === "deck" && item.canonical_game_id === expandedDeck;
            const card =
              item.type === "deck" ? (
                <GameDeckCard
                  deck={item}
                  expanded={isExpanded}
                  selecting={selecting}
                  selected={selecting ? isSelected(item) : undefined}
                  showRemaining={sort === "fastest"}
                  onExpand={() => updateParam("deck", String(item.canonical_game_id))}
                  onCollapse={() => updateParam("deck", "")}
                  onOpen={saveScroll}
                  onToggleSelect={() => toggleSelected(item)}
                />
              ) : (
                <GameCard
                  game={item}
                  showRemaining={sort === "fastest"}
                  selected={selecting ? isSelected(item) : undefined}
                  to={selecting ? undefined : `/games/${item.platform_game_id}`}
                  onClick={selecting ? () => toggleSelected(item) : saveScroll}
                />
              );
            const key = itemKey(item);
            // While a deck is expanded only that game is shown; the others keep
            // their grid slots so the expanded deck stays exactly where it was.
            // motion wrappers with layout: sort changes FLIP-reorder the cards
            return expandedDeck !== null && !isExpanded ? (
              <motion.div key={key} layout transition={flipTransition} className="invisible">
                {card}
              </motion.div>
            ) : (
              <motion.div
                key={key}
                layout
                transition={flipTransition}
                data-deck-expanded={isExpanded ? "true" : undefined}
              >
                {card}
              </motion.div>
            );
          })}
        </div>
        </LayoutGroup>
      ) : (
        <LayoutGroup>
        <div className="flex flex-col gap-1.5">
          {games.map((item) => {
            // list view shows one row per entry; a deck stands for its best member
            const row: Game =
              item.type === "deck"
                ? { ...item.members[0], name: item.name, sgdb_cover_url: item.members[0].sgdb_cover_url ?? item.cover_url }
                : item;
            return (
              <motion.div key={itemKey(item)} layout transition={flipTransition}>
                <GameRow
                  game={row}
                  showRemaining={sort === "fastest"}
                  selected={selecting ? isSelected(item) : undefined}
                  to={selecting ? undefined : `/games/${row.platform_game_id}`}
                  onClick={selecting ? () => toggleSelected(item) : saveScroll}
                />
              </motion.div>
            );
          })}
        </div>
        </LayoutGroup>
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
