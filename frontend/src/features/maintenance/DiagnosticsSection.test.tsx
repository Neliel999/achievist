import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Diagnostics, DiagnosticsLogs } from "../../types";
import { DiagnosticsSection } from "./DiagnosticsSection";
import type { DiagnosticsSectionProps } from "./DiagnosticsSection";

const INFO: Diagnostics = {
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

function setup(overrides: Partial<DiagnosticsSectionProps> = {}) {
  const props: DiagnosticsSectionProps = {
    level: "WARNING",
    onLevelChange: vi.fn(),
    info: { isPending: false, isError: false, error: null, data: INFO },
    logs: { isPending: false, isError: false, error: null, data: LOGS },
    loading: false,
    copying: false,
    onRefresh: vi.fn(),
    onCopyDiagnostics: vi.fn(),
    ...overrides,
  };
  render(<DiagnosticsSection {...props} />);
  return props;
}

describe("DiagnosticsSection", () => {
  it("renders the version chip and formatted log lines", () => {
    setup();

    expect(
      screen.getByText(/v1\.2\.3 · python 3\.12\.16 · 3\/500 lines/),
    ).toBeInTheDocument();
    const pre = screen.getByText(/app\.main: something broke/);
    expect(pre.tagName).toBe("PRE");
    expect(pre.textContent).toBe("2026-12-25 10:00:00 WARNING  app.main: something broke");
  });

  it("shows the empty-log message for the selected level", () => {
    setup({ level: "ERROR", logs: { isPending: false, isError: false, error: null, data: { ...LOGS, lines: [] } } });
    expect(screen.getByText("Nothing logged at ERROR or above yet.")).toBeInTheDocument();
  });

  it("shows the loading pre while the logs query is pending", () => {
    setup({ logs: { isPending: true, isError: false, error: null, data: undefined } });
    const pre = screen.getByText("Loading…");
    expect(pre.tagName).toBe("PRE");
    expect(screen.getByRole("button", { name: /refresh/i })).toBeEnabled();
  });

  it("wires the level select with its four options", () => {
    const props = setup();
    const select = screen.getByLabelText("Minimum log level");
    expect(select).toHaveValue("WARNING");
    for (const level of ["DEBUG", "INFO", "WARNING", "ERROR"]) {
      expect(screen.getByRole("option", { name: `${level}+` })).toBeInTheDocument();
    }

    fireEvent.change(select, { target: { value: "ERROR" } });
    expect(props.onLevelChange).toHaveBeenCalledWith("ERROR");
  });

  it("wires the refresh and copy buttons and shows their busy states", () => {
    const props = setup();
    fireEvent.click(screen.getByRole("button", { name: /^refresh$/i }));
    fireEvent.click(screen.getByRole("button", { name: /copy diagnostics/i }));
    expect(props.onRefresh).toHaveBeenCalledTimes(1);
    expect(props.onCopyDiagnostics).toHaveBeenCalledTimes(1);
  });

  it("shows Loading… on Refresh while fetching", () => {
    setup({ loading: true });
    expect(screen.getByRole("button", { name: /loading…/i })).toBeDisabled();
  });

  it("shows Copying… and disables the copy button while copying", () => {
    setup({ copying: true });
    expect(screen.getByRole("button", { name: /copying…/i })).toBeDisabled();
  });

  it("shows the info fallback when info fails with no data", () => {
    setup({ info: { isPending: false, isError: true, error: new Error("nope"), data: undefined } });
    expect(screen.getByText("Could not load diagnostics.")).toBeInTheDocument();
    expect(screen.queryByText(/v1\.2\.3/)).not.toBeInTheDocument();
  });

  it("keeps the version chip and warns when info fails over cached data", () => {
    setup({ info: { isPending: false, isError: true, error: new Error("nope"), data: INFO } });
    expect(screen.getByText(/v1\.2\.3/)).toBeInTheDocument();
    expect(screen.getByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
  });
});
