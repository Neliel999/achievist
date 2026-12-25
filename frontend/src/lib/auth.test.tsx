import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SessionUser, SyncProgress } from "../types";

vi.mock("../api", () => ({
  api: {
    authStatus: vi.fn(),
    logout: vi.fn(),
  },
  onUnauthorized: vi.fn(() => () => {}),
}));

// imported after the mock so the modules under test pick up the stub
const { api, onUnauthorized } = await import("../api");
const { AuthGate, useAuth } = await import("./auth");
const { useAppStore } = await import("../store/appStore");
const { appQueryDefaults } = await import("./queryClient");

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

/** Renders a button that calls the authenticated logout, like the real nav does. */
function LogoutProbe() {
  const { logout } = useAuth();
  return <button onClick={() => void logout()}>log out</button>;
}

function renderGate() {
  const client = new QueryClient({ defaultOptions: appQueryDefaults });
  render(
    <QueryClientProvider client={client}>
      <AuthGate>
        <LogoutProbe />
      </AuthGate>
    </QueryClientProvider>,
  );
  return client;
}

describe("AuthGate session end", () => {
  beforeEach(() => {
    vi.mocked(api.authStatus).mockResolvedValue({ logged_in: true, user, needs_setup: false });
    vi.mocked(api.logout).mockResolvedValue({ status: "ok" });
    vi.mocked(onUnauthorized).mockClear();
    useAppStore.getState().setProgress(null);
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
});
