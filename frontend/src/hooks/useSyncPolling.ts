import { useCallback, useEffect, useRef } from "react";
import { api } from "../api";
import { useAppStore } from "../store/appStore";
import { useSettings } from "../store/settingsStore";
import { useToast } from "../lib/toast";

const UNLOCK_CURSOR_KEY = "pantheon.lastUnlockSeen";

/**
 * The app-shell polling loops, moved out of App.tsx: sync progress while a
 * sync runs, plus a slow background sweep for unlocks from scheduled syncs.
 * Mount once (App does) — the loops own their timers.
 */
export function useSyncPolling() {
  const toast = useToast();
  const loadSummary = useAppStore((s) => s.loadSummary);
  const loadAccountErrors = useAppStore((s) => s.loadAccountErrors);
  const setProgress = useAppStore((s) => s.setProgress);
  const wasRunning = useRef(false);

  // Poll for newly-unlocked achievements (from any sync, manual or scheduled)
  // independent of whether a sync is actively running right now, so
  // background scheduled syncs still surface a toast while the tab is open.
  // In-flight guard: the post-sync sweep and the 45s poll can overlap, and
  // without this both would toast the same events before the cursor advances.
  const unlocksInFlight = useRef(false);
  const checkUnlocks = useCallback(async () => {
    if (!useSettings.getState().unlockToasts) return;
    if (unlocksInFlight.current) return;
    unlocksInFlight.current = true;
    try {
      // First time this ships (no stored cursor yet): start from "now" so we
      // don't dump every historical unlock ever buffered as a toast flood.
      if (!localStorage.getItem(UNLOCK_CURSOR_KEY)) {
        localStorage.setItem(UNLOCK_CURSOR_KEY, new Date().toISOString());
        return;
      }
      const since = localStorage.getItem(UNLOCK_CURSOR_KEY) ?? "";
      const { events } = await api.familyActivity(since);
      for (const e of events) {
        const who = e.is_you ? null : e.display_name || e.username;
        toast.achievement({
          name: e.achievement_name || "Achievement unlocked",
          subtitle: (who ? `${who} · ` : "") + e.game_name + (e.points ? ` · ${e.points} pts` : ""),
          icon: e.icon_url,
        });
      }
      if (events.length > 0) {
        localStorage.setItem(UNLOCK_CURSOR_KEY, events[events.length - 1].unlocked_at);
      }
    } catch {
      /* ignore */
    } finally {
      unlocksInFlight.current = false;
    }
  }, [toast]);

  useEffect(() => {
    loadSummary();
    loadAccountErrors();
  }, [loadSummary, loadAccountErrors]);

  // poll sync progress while a sync is running
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const p = await api.syncProgress();
        if (cancelled) return;
        setProgress(p);
        if (p.running) {
          wasRunning.current = true;
          timer = window.setTimeout(tick, 2000);
        } else {
          if (wasRunning.current) {
            // Entries are per account, so several can share a platform. Group
            // the failures by platform with their counts, so the number in the
            // message and the names listed after it always agree.
            const entries = Object.entries(p.accounts ?? {});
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
          }
          wasRunning.current = false;
          loadSummary();
          loadAccountErrors();
        }
      } catch {
        /* ignore */
      }
    };
    tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [loadSummary, loadAccountErrors, setProgress, checkUnlocks, toast]);

  // background poll, so scheduled syncs (not just manually-triggered ones)
  // also surface a toast while the tab is open
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const tick = async () => {
      await checkUnlocks();
      if (!cancelled) timer = window.setTimeout(tick, 45000);
    };
    timer = window.setTimeout(tick, 45000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [checkUnlocks]);
}
