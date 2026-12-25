import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
const { createQueryWrapper } = await import("../../lib/queryClient");
const { AccountsPage } = await import("./AccountsPage");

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
});
