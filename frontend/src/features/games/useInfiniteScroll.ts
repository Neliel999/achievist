import { useEffect, useRef } from "react";

/** Auto-load the next page when the sentinel scrolls into view. */
export function useInfiniteScroll({
  hasMore,
  loading,
  isError,
  fetchNextPage,
}: {
  hasMore: boolean;
  loading: boolean;
  isError: boolean;
  fetchNextPage: () => unknown;
}) {
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || !hasMore || isError) return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && !loading) {
          void fetchNextPage();
        }
      },
      { rootMargin: "600px" },
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [hasMore, loading, fetchNextPage, isError]);
  return sentinelRef;
}
