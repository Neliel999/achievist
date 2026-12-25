import { useQuery } from "@tanstack/react-query";
import { api } from "../api";

/**
 * App-shell server state consumed across the shell (header summary, nav
 * badge, profile art/edit modal). Fixed keys so every consumer shares one
 * cache entry and sync-completion invalidations refresh all of them at once.
 */
export function useSummary() {
  return useQuery({ queryKey: ["summary"], queryFn: () => api.summary() });
}

/** Count of connected accounts whose last sync failed (nav badge). */
export function useAccountErrors() {
  return useQuery({
    queryKey: ["account-errors"],
    queryFn: async () => (await api.accounts()).filter((a) => a.status === "error").length,
  });
}

/** The user's display name/avatar, background art and sharing preference. */
export function useProfile() {
  return useQuery({ queryKey: ["profile"], queryFn: () => api.profile() });
}
