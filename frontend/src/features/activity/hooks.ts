import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api";
import type { FamilyUnlockEvent } from "../../types";

const FEED_LIMIT = 50;
const DEFAULT_INTERVAL_MS = 45_000;

/**
 * The family-activity feed, newest first.
 *
 * The feed lives entirely in the query cache under one key: the queryFn reads
 * the previous feed from the cache and returns the merged list, with the
 * cursor implied by the newest cached event. That keeps the queryFn pure — a
 * fetch superseded by an invalidation is simply discarded instead of mutating
 * shared state — and lets `queryClient.clear()` (logout) reset the feed with
 * everything else.
 *
 * Polling: `refetchInterval` timers belong to each OBSERVER, not to the query,
 * so two consumers with intervals would run two offset timers. Only the app
 * shell (useSyncPolling) passes the interval; view consumers pass `false` so
 * they own no timer. They still issue one mount-time refetch each (queries
 * default to staleTime 0), which reads the cached feed and merges into it
 * rather than starting an independent poll. `refetchIntervalInBackground`
 * preserves the old setTimeout-loop behavior of polling in hidden tabs
 * (browsers throttle them, but they kept firing).
 */
export function useFamilyActivityFeed(intervalMs: number | false = DEFAULT_INTERVAL_MS) {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: ["family-activity"],
    queryFn: async () => {
      const prev = queryClient.getQueryData<FamilyUnlockEvent[]>(["family-activity"]) ?? [];
      const res = await api.familyActivity(prev[0]?.unlocked_at ?? "");
      return res.events.length
        ? [...res.events].reverse().concat(prev).slice(0, FEED_LIMIT)
        : prev;
    },
    refetchInterval: intervalMs,
    refetchIntervalInBackground: true,
  });
}

/** The activity dashboard: streaks, playtime, heatmap and recent unlock feed. */
export function useActivity() {
  return useQuery({ queryKey: ["activity"], queryFn: () => api.activity() });
}
