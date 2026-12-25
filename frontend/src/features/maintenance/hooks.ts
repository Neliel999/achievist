import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api";
import type { Diagnostics } from "../../types";

/** Family accounts list. Mutations below invalidate ["users"]. */
export function useUsers() {
  return useQuery({ queryKey: ["users"], queryFn: () => api.users() });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { username: string; password: string; display_name?: string }) =>
      api.createUser(body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["users"] }),
  });
}

export function useDeleteUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.deleteUser(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["users"] }),
  });
}

export function useHltbRefresh() {
  return useMutation({ mutationFn: () => api.hltbRefresh() });
}

export function useCoverRefresh() {
  return useMutation({ mutationFn: () => api.sgdbRefresh(true) });
}

/** Backups list plus its keep/interval settings. Key ["backups"]. */
export function useBackups() {
  return useQuery({ queryKey: ["backups"], queryFn: () => api.backups() });
}

export function useCreateBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.createBackup(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["backups"] }),
  });
}

export function useDeleteBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (filename: string) => api.deleteBackup(filename),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["backups"] }),
  });
}

export function useDiagnostics() {
  return useQuery({ queryKey: ["diagnostics"], queryFn: () => api.diagnostics() });
}

/** Server log tail for the selected minimum level. Key ["diagnostics-logs", { limit, level }]. */
export function useDiagnosticsLogs(level: string, limit: number = 200) {
  return useQuery({
    queryKey: ["diagnostics-logs", { limit, level }],
    queryFn: () => api.diagnosticsLogs(limit, level),
    // keep the previous level's lines on screen while the new level loads,
    // instead of blanking to "Loading…"
    placeholderData: keepPreviousData,
  });
}

/**
 * Bundles the current diagnostics view into the clipboard. Returns a user-facing
 * warning when the clipboard API is unavailable (plain-http LAN installs), or
 * null on a successful copy; throws with a "Could not copy: ..." message on any
 * other failure.
 */
export function useCopyDiagnostics() {
  return useMutation({
    mutationFn: async ({ level, info }: { level: string; info: Diagnostics | null }) => {
      try {
        const logs = await api.diagnosticsLogs(200, level);
        const bundle = [
          `Achievist diagnostics — ${new Date().toISOString()}`,
          `app version: ${info?.version ?? "unknown"}`,
          `server: python ${info?.python ?? "?"} on ${info?.platform ?? "?"}`,
          // Path only, never the query string: a pasted report must not carry
          // whatever happened to be in the URL.
          `page: ${window.location.pathname}`,
          `browser: ${navigator.userAgent}`,
          `log buffer: ${logs.buffer_size}/${logs.buffer_capacity} lines kept, ${logs.lines.length} attached`,
          "",
          ...logs.lines.map((line) => `${line.time} ${line.level.padEnd(8)} ${line.logger}: ${line.message}`),
        ].join("\n");
        // navigator.clipboard only exists in a secure context — a homelab
        // install reached over plain http on the LAN has none.
        const clipboard = navigator.clipboard;
        if (!clipboard) {
          return "The clipboard needs https — select the lines above and copy them by hand.";
        }
        await clipboard.writeText(bundle);
        return null;
      } catch (e) {
        throw new Error("Could not copy: " + String(e instanceof Error ? e.message : e));
      }
    },
  });
}
