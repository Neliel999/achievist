import { create } from "zustand";
import { api } from "../api";
import type { SyncProgress } from "../types";

/**
 * App-shell transient state: the in-flight sync progress and the trigger that
 * starts a sync. Server data (summary, accounts, profile) lives in TanStack
 * Query hooks; the polling loops live in hooks/useSyncPolling.
 */
interface AppStore {
  progress: SyncProgress | null;
  setProgress: (p: SyncProgress | null) => void;
  /** Starts a sync; resolves to an error message on failure, null on success. */
  runSync: () => Promise<string | null>;
}

export const useAppStore = create<AppStore>((set) => ({
  progress: null,
  setProgress: (p) => set({ progress: p }),
  runSync: async () => {
    try {
      await api.syncAll();
    } catch (e) {
      return String(e instanceof Error ? e.message : e);
    }
    // Mark the run active before any progress fetch so the poller engages
    // immediately for a button-started run (issue #144) instead of waiting
    // for a timer that was never armed.
    set((s) => ({
      progress: s.progress
        ? { ...s.progress, running: true }
        : { running: true, started_at: null, accounts: {} },
    }));
    return null;
  },
}));
