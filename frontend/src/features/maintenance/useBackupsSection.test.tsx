import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { BackupsResponse } from "../../types";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));

vi.mock("../../lib/toast", () => ({ useToast: () => toast }));

vi.mock("../../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  api: {
    backups: vi.fn(),
    createBackup: vi.fn(),
    deleteBackup: vi.fn(),
  },
}));

const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useBackupsSection } = await import("./useBackupsSection");
const { BackupsSection } = await import("./BackupsSection");

const BACKUPS: BackupsResponse = {
  backups: [{ filename: "backup-1.sql.gz", created_at: "2026-12-01T00:00:00Z", size_bytes: 2048 }],
  keep_count: 14,
  interval_hours: 24,
};

function Harness() {
  const { backups, keepCount, intervalHours, creating, onCreateNow, onRemove } = useBackupsSection();
  return (
    <BackupsSection
      backups={backups}
      keepCount={keepCount}
      intervalHours={intervalHours}
      creating={creating}
      onCreateNow={onCreateNow}
      onRemove={onRemove}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.backups).mockResolvedValue(BACKUPS);
  vi.mocked(api.createBackup).mockResolvedValue({ filename: "backup-2.sql.gz" });
  vi.mocked(api.deleteBackup).mockResolvedValue(undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useBackupsSection", () => {
  it("falls back to 14/24 defaults in the intro while the query is pending", () => {
    vi.mocked(api.backups).mockReturnValue(new Promise<BackupsResponse>(() => {}));
    render(<Harness />, { wrapper: createQueryWrapper() });

    expect(
      screen.getByText(/runs automatically every 24h, keeping the most recent 14\./),
    ).toBeInTheDocument();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });

  it("confirms before deleting a backup and cancels when declined", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<Harness />, { wrapper: createQueryWrapper() });
    await screen.findByText("backup-1.sql.gz");

    const buttons = screen.getAllByRole("button");
    act(() => {
      fireEvent.click(buttons[buttons.length - 1]);
    });

    expect(confirmSpy).toHaveBeenCalledWith("Delete backup backup-1.sql.gz?");
    expect(api.deleteBackup).not.toHaveBeenCalled();
  });

  it("deletes a backup after confirmation, toasts success and refreshes the list", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<Harness />, { wrapper: createQueryWrapper() });
    await screen.findByText("backup-1.sql.gz");

    const buttons = screen.getAllByRole("button");
    await act(async () => {
      fireEvent.click(buttons[buttons.length - 1]);
    });

    await waitFor(() => expect(api.deleteBackup).toHaveBeenCalledWith("backup-1.sql.gz"));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Backup deleted"));
    await waitFor(() => expect(api.backups).toHaveBeenCalledTimes(2));
  });

  it("creates a backup, toasts success and refreshes the list", async () => {
    render(<Harness />, { wrapper: createQueryWrapper() });
    await screen.findByText("backup-1.sql.gz");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /create backup now/i }));
    });

    await waitFor(() => expect(api.createBackup).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Backup created"));
    await waitFor(() => expect(api.backups).toHaveBeenCalledTimes(2));
  });
});
