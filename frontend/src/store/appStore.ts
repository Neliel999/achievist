import { create } from "zustand";
import { api } from "../api";
import { sessionGeneration } from "../lib/session";
import type { SyncProgress } from "../types";

/**
 * App-shell transient state: the in-flight sync progress and the trigger that
 * starts a sync. Server data (summary, accounts, profile) lives in TanStack
 * Query hooks; the polling loops live in hooks/useSyncPolling.
 */
export type RunSyncResult =
  | { status: "ok" }
  | { status: "error"; message: string }
  | { status: "cancelled" };

interface AppStore {
  progress: SyncProgress | null;
  setProgress: (p: SyncProgress | null) => void;
  /** Starts a sync; reports success, an error message, or cancellation. */
  runSync: () => Promise<RunSyncResult>;
}

export const useAppStore = create<AppStore>((set) => ({
  progress: null,
  setProgress: (p) => set({ progress: p }),
  runSync: async () => {
    // Capture the session: if it ends while the request is in flight, the
    // continuation below must not recreate the progress endSession cleared.
    const gen = sessionGeneration();
    try {
      await api.syncAll();
    } catch (e) {
      if (gen !== sessionGeneration()) return { status: "cancelled" };
      return { status: "error", message: String(e instanceof Error ? e.message : e) };
    }
    if (gen !== sessionGeneration()) return { status: "cancelled" };
    // Mark the run active before any progress fetch so the poller engages
    // immediately for a button-started run (issue #144) instead of waiting
    // for a timer that was never armed.
    set((s) => ({
      progress: s.progress
        ? { ...s.progress, running: true }
        : { running: true, started_at: null, accounts: {} },
    }));
    return { status: "ok" };
  },
}));
