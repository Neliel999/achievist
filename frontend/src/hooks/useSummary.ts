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
  // Same key and queryFn as useAccounts (features/accounts/hooks.ts): the
  // badge and the accounts page share one request and one cache entry, so an
  // account mutation can never leave the badge stale. `select` derives only
  // the failed count.
  return useQuery({
    queryKey: ["accounts"],
    queryFn: () => api.accounts(),
    select: (accounts) => accounts.filter((a) => a.status === "error").length,
  });
}

/** The user's display name/avatar, background art and sharing preference. */
export function useProfile() {
  return useQuery({ queryKey: ["profile"], queryFn: () => api.profile() });
}
