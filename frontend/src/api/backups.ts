import type { BackupsResponse } from "../types";
import { get, send } from "./client";

export const backupsApi = {
  backups: () => get<BackupsResponse>("/api/backups"),
  createBackup: () => send<{ filename: string }>("/api/backups", "POST"),
  deleteBackup: (filename: string) =>
    send<void>(`/api/backups/${encodeURIComponent(filename)}`, "DELETE"),
};
