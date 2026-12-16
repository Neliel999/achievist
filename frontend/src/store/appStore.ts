import { create } from "zustand";
import { api } from "../api";
import type { Summary, SyncProgress } from "../types";

/**
 * App-shell state (Calino-style store). The summary bar, sync progress and
 * the accounts error badge used to be useState + polling effects inside
 * App.tsx; they are app-global, so they live here now. The polling loops
 * themselves are in hooks/useSyncPolling.
 */
interface AppStore {
  summary: Summary | null;
  progress: SyncProgress | null;
  accountErrors: number;
  loadSummary: () => void;
  loadAccountErrors: () => void;
  setProgress: (p: SyncProgress | null) => void;
  /** Starts a sync; resolves to an error message on failure, null on success. */
  syncAll: () => Promise<string | null>;
}

export const useAppStore = create<AppStore>((set) => ({
  summary: null,
  progress: null,
  accountErrors: 0,
  loadSummary: () => {
    api.summary().then((s) => set({ summary: s })).catch(() => set({ summary: null }));
  },
  loadAccountErrors: () => {
    api
      .accounts()
      .then((a) => set({ accountErrors: a.filter((x) => x.status === "error").length }))
      .catch(() => {});
  },
  setProgress: (p) => set({ progress: p }),
  syncAll: async () => {
    try {
      await api.syncAll();
    } catch (e) {
      return String(e instanceof Error ? e.message : e);
    }
    set((s) => ({ progress: s.progress ? { ...s.progress, running: true } : s.progress }));
    const p = await api.syncProgress().catch(() => null);
    if (p) set({ progress: p });
    return null;
  },
}));
