import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BackupsResponse, Diagnostics, DiagnosticsLogs, UserListItem } from "../../types";

vi.mock("../../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  api: {
    users: vi.fn(),
    createUser: vi.fn(),
    deleteUser: vi.fn(),
    hltbRefresh: vi.fn(),
    sgdbRefresh: vi.fn(),
    backups: vi.fn(),
    createBackup: vi.fn(),
    deleteBackup: vi.fn(),
    diagnostics: vi.fn(),
    diagnosticsLogs: vi.fn(),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { MaintenancePage } = await import("./MaintenancePage");

const USERS: UserListItem[] = [
  {
    id: 1,
    username: "alice",
    display_name: "Alice",
    is_admin: true,
    avatar_url: null,
    created_at: "2026-01-01T00:00:00Z",
    share_stats: true,
  },
];

const BACKUPS: BackupsResponse = {
  backups: [{ filename: "backup-1.sql.gz", created_at: "2026-12-01T00:00:00Z", size_bytes: 2048 }],
  keep_count: 14,
  interval_hours: 24,
};

const DIAGNOSTICS: Diagnostics = {
  version: "1.2.3",
  python: "3.12.16",
  platform: "linux",
  log_buffer_size: 3,
  log_buffer_capacity: 500,
};

const LOGS: DiagnosticsLogs = {
  buffer_size: 3,
  buffer_capacity: 500,
  count: 1,
  lines: [{ time: "2026-12-25 10:00:00", level: "WARNING", logger: "app.main", message: "something broke" }],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.users).mockResolvedValue(USERS);
  vi.mocked(api.backups).mockResolvedValue(BACKUPS);
  vi.mocked(api.diagnostics).mockResolvedValue(DIAGNOSTICS);
  vi.mocked(api.diagnosticsLogs).mockResolvedValue(LOGS);
});

describe("MaintenancePage", () => {
  it("loads family accounts, backups and diagnostics from the server", async () => {
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("Alice")).toBeInTheDocument();
    expect(await screen.findByText("backup-1.sql.gz")).toBeInTheDocument();
    expect(await screen.findByText(/something broke/)).toBeInTheDocument();
    expect(screen.getByText(/1\.2\.3/)).toBeInTheDocument();
  });

  it("creates a backup and refreshes the backups list", async () => {
    vi.mocked(api.createBackup).mockResolvedValue({ filename: "backup-2.sql.gz" });
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });

    fireEvent.click(await screen.findByRole("button", { name: /create backup now/i }));

    await waitFor(() => expect(api.createBackup).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(api.backups).toHaveBeenCalledTimes(2));
  });

  it("fetches logs for the selected level", async () => {
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });
    await screen.findByText(/something broke/);

    fireEvent.change(screen.getByLabelText("Minimum log level"), { target: { value: "ERROR" } });

    await waitFor(() => expect(api.diagnosticsLogs).toHaveBeenCalledWith(200, "ERROR"));
  });

  it("shows the users error when the family accounts query fails", async () => {
    vi.mocked(api.users).mockRejectedValue(new ApiError(500, "users unavailable"));
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("users unavailable")).toBeInTheDocument();
  });

  it("shows the backups error when the backups query fails", async () => {
    vi.mocked(api.backups).mockRejectedValue(new Error("network down"));
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("Could not load backups.")).toBeInTheDocument();
  });

  it("keeps the cached backups list when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    render(<MaintenancePage />, { wrapper: createQueryWrapper(client) });
    expect(await screen.findByText("backup-1.sql.gz")).toBeInTheDocument();

    vi.mocked(api.backups).mockRejectedValueOnce(new ApiError(500, "network down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["backups"] });
    });

    expect(screen.getByText("backup-1.sql.gz")).toBeInTheDocument();
    // findByText: the failed refetch lands asynchronously after invalidation
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("network down")).not.toBeInTheDocument();
  });

  it("shows the diagnostics error when the diagnostics query fails", async () => {
    vi.mocked(api.diagnostics).mockRejectedValue(new ApiError(503, "diagnostics unavailable"));
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("diagnostics unavailable")).toBeInTheDocument();
  });

  it("shows the diagnostics error when the logs query fails", async () => {
    vi.mocked(api.diagnosticsLogs).mockRejectedValue(new ApiError(500, "logs unavailable"));
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });

    expect(await screen.findByText("logs unavailable")).toBeInTheDocument();
  });

  it("gives the family-user inputs accessible names and names the remove button", async () => {
    render(<MaintenancePage />, { wrapper: createQueryWrapper() });
    expect(await screen.findByLabelText("Username")).toBeInTheDocument();
    expect(screen.getByLabelText("Display name (optional)")).toBeInTheDocument();
    expect(screen.getByLabelText("Password (8+ characters)")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Remove Alice" })).toBeInTheDocument();
  });
});
