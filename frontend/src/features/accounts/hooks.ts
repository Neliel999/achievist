import { useQuery } from "@tanstack/react-query";
import { api } from "../../api";

/**
 * The connected-accounts list. Shared key `["accounts"]`: every consumer
 * (accounts page, games filter, connect modal) sees one request and one
 * cache entry; mutations in this file's consumers invalidate the same key.
 */
export function useAccounts() {
  return useQuery({ queryKey: ["accounts"], queryFn: () => api.accounts() });
}
