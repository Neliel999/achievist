import type { SyncProgress } from "../types";
import { get, send } from "./client";

export const syncApi = {
  syncAll: () => send<{ status: string }>("/api/sync", "POST"),
  syncProgress: () => get<SyncProgress>("/api/sync/progress"),
};
