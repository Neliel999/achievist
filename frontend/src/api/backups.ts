import type { BackupsResponse, CreateBackupResponse } from "../types";
import { get, send } from "./client";

export const backupsApi = {
  backups: () => get<BackupsResponse>("/api/backups"),
  createBackup: () => send<CreateBackupResponse>("/api/backups", "POST"),
  deleteBackup: (filename: string) =>
    send<void>(`/api/backups/${encodeURIComponent(filename)}`, "DELETE"),
};
