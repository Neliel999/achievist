import { useEffect, useRef } from "react";

// Scroll position + how many items were loaded when we left, so returning via
// back/forward can reload enough pages before restoring the scroll offset —
// restoring Y on a freshly-mounted, mostly-empty infinite-scroll list is a
// no-op otherwise. Keyed by the filter query string so a different filter
// combination doesn't restore into a scroll position that no longer matches.
const SCROLL_KEY = "pantheon.gamesScroll";

/**
 * Remembers scroll position + loaded item count when the user opens a game,
 * and on return reloads enough pages to restore that position. Only restores
 * when the filters match what they were when we left.
 */
export function useGamesScrollRestore({
  filterKey,
  gameCount,
  loading,
  initialLoading,
  hasMore,
  isError,
  fetchNextPage,
}: {
  filterKey: string;
  gameCount: number;
  loading: boolean;
  initialLoading: boolean;
  hasMore: boolean;
  isError: boolean;
  fetchNextPage: () => unknown;
}) {
  // Saved explicitly at the moment of navigating away (in saveScroll below),
  // not from an unmount-cleanup effect — by the time a route change actually
  // unmounts this page, the scroll position has often already reset to 0,
  // so that timing can't be trusted.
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
    // Wait for the first page to actually land — `hasNextPage` is false before
    // that, which would otherwise look like "no more pages" and abandon the
    // restore before real data has arrived.
    if (initialLoading) return;
    const pending = pendingRestore.current;
    if (!pending || loading || isError) return;
    if (gameCount >= pending.itemCount || !hasMore) {
      requestAnimationFrame(() => window.scrollTo(0, pending.scrollY));
      pendingRestore.current = null;
      return;
    }
    void fetchNextPage();
  }, [initialLoading, gameCount, loading, hasMore, fetchNextPage, isError]);

  // Cards navigate via real links now; this only preserves scroll position
  // for the back button (see pendingRestore above).
  function saveScroll() {
    try {
      sessionStorage.setItem(
        SCROLL_KEY,
        JSON.stringify({ filterKey, scrollY: window.scrollY, itemCount: gameCount }),
      );
    } catch {
      /* ignore */
    }
  }

  return saveScroll;
}
