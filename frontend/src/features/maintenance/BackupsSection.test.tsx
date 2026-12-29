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
import type { BackupsSectionProps } from "./BackupsSection";

const BACKUPS: BackupsResponse = {
  backups: [{ filename: "backup-1.sql.gz", created_at: "2026-12-01T00:00:00Z", size_bytes: 2048 }],
  keep_count: 14,
  interval_hours: 24,
};

function setup(overrides: Partial<BackupsSectionProps> = {}) {
  const props: BackupsSectionProps = {
    backups: { isPending: false, isError: false, error: null, data: BACKUPS },
    keepCount: 14,
    intervalHours: 24,
    creating: false,
    onCreateNow: vi.fn(),
    onRemove: vi.fn(),
    ...overrides,
  };
  render(<BackupsSection {...props} />);
  return props;
}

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

describe("BackupsSection", () => {
  it("renders the keep/interval copy and a downloadable backup row", () => {
    setup();
    expect(
      screen.getByText(/runs automatically every 24h, keeping the most recent 14\./),
    ).toBeInTheDocument();
    expect(screen.getByText("backup-1.sql.gz")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /download/i });
    expect(link).toHaveAttribute("href", "/api/backups/backup-1.sql.gz");
    expect(link).toHaveAttribute("download");
  });

  it("URL-encodes the backup filename in the download link", () => {
    setup({
      backups: {
        isPending: false,
        isError: false,
        error: null,
        data: {
          ...BACKUPS,
          backups: [
            { filename: "my backup.sql.gz", created_at: "2026-12-01T00:00:00Z", size_bytes: 2048 },
          ],
        },
      },
    });
    expect(screen.getByRole("link", { name: /download/i })).toHaveAttribute(
      "href",
      "/api/backups/my%20backup.sql.gz",
    );
  });

  it("calls onCreateNow from the create button and shows the creating state", () => {
    const props = setup();
    fireEvent.click(screen.getByRole("button", { name: /create backup now/i }));
    expect(props.onCreateNow).toHaveBeenCalledTimes(1);
  });

  it("shows Creating… and disables the create button while creating", () => {
    setup({ creating: true });
    expect(screen.getByRole("button", { name: /creating…/i })).toBeDisabled();
  });

  it("asks to remove the clicked backup", () => {
    const props = setup();
    const buttons = screen.getAllByRole("button");
    fireEvent.click(buttons[buttons.length - 1]);
    expect(props.onRemove).toHaveBeenCalledWith("backup-1.sql.gz");
  });

  it("shows the empty state when there are no backups", () => {
    setup({
      backups: {
        isPending: false,
        isError: false,
        error: null,
        data: { ...BACKUPS, backups: [] },
      },
    });
    expect(screen.getByText("No backups yet.")).toBeInTheDocument();
    expect(screen.queryByText("backup-1.sql.gz")).not.toBeInTheDocument();
  });

  it("shows the loading state and the error fallback", () => {
    setup({ backups: { isPending: true, isError: false, error: null, data: undefined } });
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });

  it("shows the fallback when the backups query fails with no data", () => {
    setup({
      backups: { isPending: false, isError: true, error: new Error("down"), data: undefined },
    });
    expect(screen.getByText("Could not load backups.")).toBeInTheDocument();
  });
});

describe("BackupsSection with useBackupsSection", () => {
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
