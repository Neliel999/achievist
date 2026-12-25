import { useQuery } from "@tanstack/react-query";
import { api } from "../../api";
import type { FamilyUnlockEvent } from "../../types";

const FEED_LIMIT = 50;
const DEFAULT_INTERVAL_MS = 45_000;

// The feed's cursor and accumulated events live at module level, owned by the
// query itself: every consumer mounts the SAME query (key `["family-activity"]`),
// so react-query runs exactly one poller for the endpoint no matter how many
// components want the feed. The cursor advances only when a fetch returns
// events, and the accumulated list is what the queryFn returns, so all
// observers share one consistent newest-first feed (capped at FEED_LIMIT).
let cursor = "";
let feed: FamilyUnlockEvent[] = [];

/**
 * The family-activity feed, newest first. Polls every `intervalMs`
 * (45 s by default, matching the previous per-page poller). Consumers:
 * LeaderboardPage (display) and the app shell (unlock toasts — it filters by
 * its own persisted toast cursor, `pantheon.lastUnlockSeen`).
 */
export function useFamilyActivityFeed(intervalMs: number = DEFAULT_INTERVAL_MS) {
  return useQuery({
    queryKey: ["family-activity"],
    queryFn: async () => {
      const res = await api.familyActivity(cursor);
      if (res.events.length > 0) {
        cursor = res.events[res.events.length - 1].unlocked_at;
        feed = [...res.events].reverse().concat(feed).slice(0, FEED_LIMIT);
      }
      return feed;
    },
    refetchInterval: intervalMs,
  });
}

/** The activity dashboard: streaks, playtime, heatmap and recent unlock feed. */
export function useActivity() {
  return useQuery({ queryKey: ["activity"], queryFn: () => api.activity() });
}
