import type { Diagnostics, DiagnosticsLogs } from "../types";
import { get } from "./client";

export const diagnosticsApi = {
  // Diagnostics (admin): the server's own view of its recent log. Secret
  // values are scrubbed server-side before they get here.
  diagnostics: () => get<Diagnostics>("/api/diagnostics"),
  diagnosticsLogs: (limit?: number, level?: string) => {
    const q = new URLSearchParams();
    if (limit !== undefined) q.set("limit", String(limit));
    if (level) q.set("level", level);
    const qs = q.toString();
    return get<DiagnosticsLogs>(`/api/diagnostics/logs${qs ? `?${qs}` : ""}`);
  },
};
