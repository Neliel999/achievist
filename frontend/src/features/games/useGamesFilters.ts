import { useSearchParams } from "react-router-dom";
import { useDebounce } from "../../hooks/useDebounce";
import type { GamesFilterParams } from "./hooks";

export type ViewMode = "grid" | "list";

/**
 * Games library view state lives in the URL (via `replace`, so filter tweaks
 * don't spam browser history) so that navigating to a game and hitting Back
 * lands back on this same history entry with its query string intact.
 */
export function useGamesFilters() {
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
  const rawView = searchParams.get("view");
  const view: ViewMode = rawView === "list" || rawView === "grid" ? rawView : "grid";

  const filterParams: GamesFilterParams = {
    sort,
    platform: platform || undefined,
    console: platform === "psn" ? consoleFilter || undefined : undefined,
    completion: completion || undefined,
    search: searchDebounced || undefined,
  };

  function setParams(entries: Record<string, string>) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(entries)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        return next;
      },
      { replace: true },
    );
  }

  function updateParam(key: string, value: string) {
    setParams({ [key]: value });
  }

  return {
    sort,
    platform,
    console: consoleFilter,
    completion,
    search,
    view,
    expandedDeck,
    filterParams,
    filterKey: searchParams.toString(),
    updateParam,
    setParams,
  };
}
