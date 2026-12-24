import type { SyncProgress, SyncTriggerResponse } from "../types";
import { get, send } from "./client";

export const syncApi = {
  syncAll: () => send<SyncTriggerResponse>("/api/sync", "POST"),
  syncProgress: () => get<SyncProgress>("/api/sync/progress"),
};
