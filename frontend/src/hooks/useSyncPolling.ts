import { useCallback, useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useAppStore } from "../store/appStore";
import { useSettings } from "../store/settingsStore";
import { useToast } from "../lib/toast";
import { sessionGeneration } from "../lib/session";
import { useFamilyActivityFeed } from "../features/activity/hooks";

const UNLOCK_CURSOR_KEY = "pantheon.lastUnlockSeen";
const SYNC_POLL_MS = 2000;

/**
 * The app-shell polling loops, moved out of App.tsx: sync progress while a
 * sync runs, plus the unlock sweep over the shared family-activity feed (one
 * poller for the endpoint app-wide). Mount once (App does) — the loops own
 * their timers.
 */
export function useSyncPolling() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const progress = useAppStore((s) => s.progress);
  const setProgress = useAppStore((s) => s.setProgress);
  const running = progress?.running ?? false;
  const unlockToasts = useSettings((s) => s.unlockToasts);
  const wasRunning = useRef(false);

  // Poll sync progress only while a run is active. The interval is driven by
  // the running flag, so a run started from the sync button (appStore.runSync
  // flips it to true) and one already running on mount both engage the poller.
  // The queryFn is pure — it never writes the store. It tags the result with
  // the session it fetched under; the mirror effect below is what writes
  // progress into the store, and it drops results whose session has ended
  // (logout/401 cleared the store; a late fetch must not repopulate it).
  const { data: progressData } = useQuery({
    queryKey: ["sync-progress"],
    queryFn: async () => {
      const gen = sessionGeneration();
      return { gen, p: await api.syncProgress() };
    },
    refetchInterval: running ? SYNC_POLL_MS : false,
    // the old setTimeout loop kept polling in hidden tabs; keep that behavior
    refetchIntervalInBackground: true,
  });

  useEffect(() => {
    if (progressData && progressData.gen === sessionGeneration()) {
      setProgress(progressData.p);
    }
  }, [progressData, setProgress]);

  const { data: feed } = useFamilyActivityFeed();

  // Toast newly-unlocked achievements from the shared feed. The feed polls
  // every 45 s independently of whether a sync is active, so scheduled syncs
  // still surface a toast while the tab is open.
  useEffect(() => {
    if (!feed || !unlockToasts) return;
    const stored = localStorage.getItem(UNLOCK_CURSOR_KEY);
    const since = stored ? new Date(stored).getTime() : Number.NaN;
    // First time this ships (no stored cursor yet): start from "now" so we
    // don't dump every historical unlock ever buffered as a toast flood.
    if (Number.isNaN(since)) {
      localStorage.setItem(UNLOCK_CURSOR_KEY, new Date().toISOString());
      return;
    }
    const fresh = feed
      .filter((e) => new Date(e.unlocked_at).getTime() > since)
      .sort((a, b) => new Date(a.unlocked_at).getTime() - new Date(b.unlocked_at).getTime());
    if (fresh.length === 0) return;
    for (const e of fresh) {
      const who = e.is_you ? null : e.display_name || e.username;
      toast.achievement({
        name: e.achievement_name || "Achievement unlocked",
        subtitle: (who ? `${who} · ` : "") + e.game_name + (e.points ? ` · ${e.points} pts` : ""),
        icon: e.icon_url,
      });
    }
    localStorage.setItem(UNLOCK_CURSOR_KEY, fresh[fresh.length - 1].unlocked_at);
  }, [feed, unlockToasts, toast]);

  // Sweep for unlocks right when a sync finishes: refresh the shared feed so
  // the effect above toasts anything new.
  const checkUnlocks = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["family-activity"] });
  }, [queryClient]);

  // On running -> not-running: report the outcome, sweep unlocks and refresh
  // the server data a completed sync invalidates.
  useEffect(() => {
    if (running) {
      wasRunning.current = true;
      return;
    }
    if (!wasRunning.current) return;
    wasRunning.current = false;
    // Entries are per account, so several can share a platform. Group the
    // failures by platform with their counts, so the number in the message
    // and the names listed after it always agree.
    const entries = Object.entries(progress?.accounts ?? {});
    const errors = entries.filter(([, s]) => s.status === "error");
    if (errors.length > 0) {
      const perPlatform = new Map<string, number>();
      for (const [, s] of errors) {
        perPlatform.set(s.platform, (perPlatform.get(s.platform) ?? 0) + 1);
      }
      const failed = [...perPlatform]
        .map(([plat, n]) => (n > 1 ? `${plat} (x${n})` : plat))
        .join(", ");
      toast.error(`Sync finished with ${errors.length} error${errors.length > 1 ? "s" : ""}: ${failed}`);
    } else if (entries.length > 0) {
      toast.success("Sync complete");
    }
    checkUnlocks();
    void queryClient.invalidateQueries({ queryKey: ["summary"] });
    void queryClient.invalidateQueries({ queryKey: ["accounts"] });
  }, [running, progress, toast, checkUnlocks, queryClient]);
}
