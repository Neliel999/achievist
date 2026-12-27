import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SessionUser, SyncProgress } from "../types";

vi.mock("../api", () => ({
  api: {
    authStatus: vi.fn(),
    logout: vi.fn(),
    syncAll: vi.fn(),
    syncProgress: vi.fn(),
    familyActivity: vi.fn(),
  },
  onUnauthorized: vi.fn(() => () => {}),
}));

// imported after the mock so the modules under test pick up the stub
const { api, onUnauthorized } = await import("../api");
const { AuthGate, useAuth } = await import("./auth");
const { useAppStore } = await import("../store/appStore");
const { useSyncPolling } = await import("../hooks/useSyncPolling");
const { appQueryDefaults } = await import("./queryClient");

vi.mock("../lib/toast", () => ({
  useToast: () => ({
    achievement: vi.fn(),
    error: vi.fn(),
    success: vi.fn(),
    info: vi.fn(),
  }),
}));

const user: SessionUser = {
  id: 1,
  username: "tester",
  display_name: null,
  avatar_url: null,
  background_url: null,
  is_admin: false,
  share_stats: false,
};

const progress: SyncProgress = { running: true, started_at: null, accounts: {} };

/** The outcome of the last sync triggered by the probe button. */
let lastSyncResult: unknown;

/**
 * Drives every async path that can write session state: the sync button
 * (runSync), the sync-progress poller, and the authenticated logout.
 */
function SessionProbe() {
  const { logout } = useAuth();
  useSyncPolling();
  return (
    <>
      <button
        onClick={() =>
          void useAppStore
            .getState()
            .runSync()
            .then((result) => {
              lastSyncResult = result;
            })
        }
      >
        sync
      </button>
      <button onClick={() => void logout()}>log out</button>
    </>
  );
}

function renderGate() {
  const client = new QueryClient({ defaultOptions: appQueryDefaults });
  render(
    <QueryClientProvider client={client}>
      <AuthGate>
        <SessionProbe />
      </AuthGate>
    </QueryClientProvider>,
  );
  return client;
}

/** The 401 handler AuthGate registered with the api layer for the current render. */
function unauthorizedHandler() {
  const calls = vi.mocked(onUnauthorized).mock.calls;
  const handler = calls[calls.length - 1]?.[0];
  if (!handler) throw new Error("no 401 handler registered");
  return handler;
}
/**
 * A promise the test resolves on demand, standing in for an in-flight request.
 * Executor form because the tsconfig lib predates Promise.withResolvers.
 */
function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}
describe("AuthGate session end", () => {
  beforeEach(() => {
    vi.mocked(api.authStatus).mockResolvedValue({ logged_in: true, user, needs_setup: false });
    vi.mocked(api.logout).mockResolvedValue({ status: "ok" });
    vi.mocked(api.familyActivity).mockResolvedValue({ you_share: false, events: [] });
    vi.mocked(api.syncProgress).mockResolvedValue({ running: false, started_at: null, accounts: {} });
    vi.mocked(onUnauthorized).mockClear();
    useAppStore.getState().setProgress(null);
    lastSyncResult = undefined;
  });

  it("logout clears the query cache and the transient sync progress", async () => {
    const client = renderGate();
    await waitFor(() => expect(screen.getByText("log out")).toBeTruthy());
    // cached server state from the previous session, as a live app would have
    client.setQueryData(["summary"], { anything: true });
    useAppStore.getState().setProgress(progress);

    await act(async () => {
      fireEvent.click(screen.getByText("log out"));
    });

    expect(client.getQueryData(["summary"])).toBeUndefined();
    expect(useAppStore.getState().progress).toBeNull();
    // the app is gone; the login screen is up
    expect(screen.queryByText("log out")).toBeNull();
  });

  it("a 401 from any endpoint ends the session the same way", async () => {
    const client = renderGate();
    await waitFor(() => expect(screen.getByText("log out")).toBeTruthy());
    client.setQueryData(["accounts"], []);
    useAppStore.getState().setProgress(progress);

    const calls = vi.mocked(onUnauthorized).mock.calls;
    const handler = calls[calls.length - 1]?.[0];
    expect(handler).toBeTypeOf("function");
    await act(async () => {
      handler!();
    });

    expect(client.getQueryData(["accounts"])).toBeUndefined();
    expect(useAppStore.getState().progress).toBeNull();
    expect(screen.queryByText("log out")).toBeNull();
  });

  it.each([
    ["logout", () => act(async () => fireEvent.click(screen.getByText("log out")))],
    ["401", () => act(async () => unauthorizedHandler()())],
  ])(
    "a syncAll that resolves after a %s never writes sync progress back",
    async (_name, endTheSession) => {
      const request = deferred<{ status: "started" }>();
      vi.mocked(api.syncAll).mockReturnValueOnce(request.promise);
      renderGate();
      await waitFor(() => expect(screen.getByText("sync")).toBeTruthy());

      // the sync request is in flight when the session ends - prove the
      // click consumed one call, so resolving the deferred below exercises
      // the real late continuation (absolute counts are brittle across tests)
      const callsBeforeClick = vi.mocked(api.syncAll).mock.calls.length;
      fireEvent.click(screen.getByText("sync"));
      await waitFor(() =>
        expect(vi.mocked(api.syncAll).mock.calls.length).toBe(callsBeforeClick + 1),
      );
      await endTheSession();
      expect(useAppStore.getState().progress).toBeNull();

      // the old request resolves — its continuation must be dropped and
      // report cancellation, not success (App skips the "Sync started" toast)
      request.resolve({ status: "started" });
      await act(async () => {});
      expect(useAppStore.getState().progress).toBeNull();
      expect(lastSyncResult).toEqual({ status: "cancelled" });
    },
  );

  it.each([
    ["logout", () => act(async () => fireEvent.click(screen.getByText("log out")))],
    ["401", () => act(async () => unauthorizedHandler()())],
  ])(
    "a syncProgress poll that resolves after a %s never writes sync progress back",
    async (_name, endTheSession) => {
      const request = deferred<SyncProgress>();
      vi.mocked(api.syncProgress).mockReturnValueOnce(request.promise);
      // the mount-time poll must have started (and hold the deferred) before
      // the session ends - otherwise resolving it below would prove nothing
      const callsBeforeMount = vi.mocked(api.syncProgress).mock.calls.length;
      renderGate();
      await waitFor(() =>
        expect(vi.mocked(api.syncProgress).mock.calls.length).toBe(callsBeforeMount + 1),
      );

      // the mount-time progress poll is in flight when the session ends
      await endTheSession();
      expect(useAppStore.getState().progress).toBeNull();

      // the old poll resolves — the mirror effect must drop it
      request.resolve({ running: true, started_at: null, accounts: {} });
      await act(async () => {});
      expect(useAppStore.getState().progress).toBeNull();
    },
  );
});
