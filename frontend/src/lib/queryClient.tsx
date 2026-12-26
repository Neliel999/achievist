import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { DefaultOptions } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";

/**
 * App defaults for the server-state layer, shared by the singleton client and
 * the per-test clients so they can't drift:
 *
 * - `retry: false` — the API surfaces failures as `ApiError` with a useful
 *   `detail` message and most failures (401, 404, 400) are not transient.
 *   Retrying would re-fire `onUnauthorized` bounces and duplicate toasts.
 * - `refetchOnWindowFocus: false` — the app never refetched on focus before
 *   this layer; interval polling covers freshness.
 */
export const appQueryDefaults: DefaultOptions = {
  queries: {
    retry: false,
    refetchOnWindowFocus: false,
  },
};

/** The singleton client the app runs on (main.tsx wraps the tree in it). */
export const queryClient = new QueryClient({ defaultOptions: appQueryDefaults });

/**
 * A fresh client per test render, so cached state never leaks between tests
 * (the singleton must stay untouched by unit tests). Usage:
 * `render(<X/>, { wrapper: createQueryWrapper() })`; pass a client when the
 * test needs to drive it (e.g. invalidateQueries to simulate a failed
 * background refetch over cached data).
 */
export function createQueryWrapper(client = new QueryClient({ defaultOptions: appQueryDefaults })) {
  const Wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return Wrapper;
}
