import { act, render, screen } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Account, PlatformSchema } from "../../types";

vi.mock("../../api", () => ({
  // The page does `instanceof ApiError` to surface the server's `detail`
  // message, so the mock must export the same class object the page imports.
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    accounts: vi.fn(),
    platforms: vi.fn(),
    disconnectAccount: vi.fn(),
    syncAccount: vi.fn(),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { AccountsPage } = await import("./AccountsPage");

const SCHEMA: PlatformSchema = { key: "xbox", label: "Xbox", auth_type: "oauth", fields: [] };

describe("AccountsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders the API's error message when the accounts list fails to load", async () => {
    vi.mocked(api.platforms).mockResolvedValue([]);
    vi.mocked(api.accounts).mockRejectedValue(new ApiError(500, "Server unavailable"));

    render(<AccountsPage />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("Server unavailable")).toBeInTheDocument();
  });

  it("shows the platforms error in place of the grid when platforms fail but accounts succeed", async () => {
    const account: Account = {
      id: 1,
      platform: "steam",
      external_id: "76561198000000000",
      display_name: "Alice",
      status: "ok",
      last_error: null,
      last_synced_at: "2026-12-01T00:00:00Z",
      enabled: true,
      credentials: {},
    };
    vi.mocked(api.accounts).mockResolvedValue([account]);
    vi.mocked(api.platforms).mockRejectedValue(new ApiError(500, "platforms unavailable"));

    render(<AccountsPage />, { wrapper: createQueryWrapper() });

    // the grid needs both sides; with platform schemas missing, only the alert renders
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("platforms unavailable");
    expect(screen.queryByText("Alice")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /connect/i })).not.toBeInTheDocument();
  });

  it("keeps the cached accounts grid on screen when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    vi.mocked(api.platforms).mockResolvedValue([SCHEMA]);
    vi.mocked(api.accounts).mockResolvedValue([]);

    render(<AccountsPage />, { wrapper: createQueryWrapper(client) });
    expect(await screen.findByText("Xbox")).toBeInTheDocument();

    vi.mocked(api.accounts).mockRejectedValueOnce(new ApiError(500, "accounts down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["accounts"] });
    });

    expect(screen.getByText("Xbox")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("accounts down")).not.toBeInTheDocument();
  });
});
