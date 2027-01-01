import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BackupsResponse } from "../../types";
import { BackupsSection } from "./BackupsSection";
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
