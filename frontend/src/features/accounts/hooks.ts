import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api";

/**
 * The connected-accounts list. Shared key `["accounts"]`: every consumer
 * (accounts page, games filter, connect modal) sees one request and one
 * cache entry; mutations in this file's consumers invalidate the same key.
 */
export function useAccounts() {
  return useQuery({ queryKey: ["accounts"], queryFn: () => api.accounts() });
}

/** The platform connect-form definitions, keyed `["platforms"]`. */
export function usePlatforms() {
  return useQuery({ queryKey: ["platforms"], queryFn: () => api.platforms() });
}

export function useDisconnectAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.disconnectAccount(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });
}

export function useSyncAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.syncAccount(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });
}

/** Connecting or editing an account changes the shared `["accounts"]` list. */
export function useConnectAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Parameters<typeof api.connectAccount>[0]) => api.connectAccount(body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });
}

/** GOG's paste-the-code submit connects the account server-side. */
export function useGogSubmitCode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (code: string) => api.gogSubmitCode(code),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });
}
