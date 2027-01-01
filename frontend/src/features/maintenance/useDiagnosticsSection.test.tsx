import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Diagnostics, DiagnosticsLogs } from "../../types";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));

vi.mock("../../lib/toast", () => ({ useToast: () => toast }));

vi.mock("../../api", () => ({
  api: {
    diagnostics: vi.fn(),
    diagnosticsLogs: vi.fn(),
  },
}));

const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useDiagnosticsSection } = await import("./useDiagnosticsSection");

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

const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/maintenance");
  vi.mocked(api.diagnostics).mockResolvedValue(INFO);
  vi.mocked(api.diagnosticsLogs).mockResolvedValue(LOGS);
});

afterEach(() => {
  vi.restoreAllMocks();
  if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
  else delete (navigator as unknown as Record<string, unknown>).clipboard;
});

describe("useDiagnosticsSection", () => {
  it("defaults to WARNING and loads info and logs", async () => {
    const { result } = renderHook(() => useDiagnosticsSection(), { wrapper: createQueryWrapper() });

    expect(result.current.level).toBe("WARNING");
    await waitFor(() => expect(result.current.info.data).toEqual(INFO));
    await waitFor(() => expect(result.current.logs.data).toEqual(LOGS));
    expect(api.diagnosticsLogs).toHaveBeenCalledWith(200, "WARNING");
    await waitFor(() => expect(result.current.loading).toBe(false));
  });

  it("refetches logs when the minimum level changes", async () => {
    const { result } = renderHook(() => useDiagnosticsSection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.info.data).toEqual(INFO));

    act(() => {
      result.current.onLevelChange("ERROR");
    });

    expect(result.current.level).toBe("ERROR");
    await waitFor(() => expect(api.diagnosticsLogs).toHaveBeenCalledWith(200, "ERROR"));
  });

  it("refetches both info and logs on refresh and tracks loading from isFetching", async () => {
    let resolveInfo!: (value: Diagnostics) => void;
    const pendingInfo = new Promise<Diagnostics>((resolve) => {
      resolveInfo = resolve;
    });
    vi.mocked(api.diagnostics).mockReset();
    vi.mocked(api.diagnostics).mockResolvedValueOnce(INFO).mockImplementationOnce(() => pendingInfo);

    const { result } = renderHook(() => useDiagnosticsSection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => {
      result.current.onRefresh();
    });

    await waitFor(() => expect(result.current.loading).toBe(true));
    expect(api.diagnostics).toHaveBeenCalledTimes(2);
    expect(api.diagnosticsLogs).toHaveBeenCalledTimes(2);

    await act(async () => {
      resolveInfo(INFO);
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
  });

  it("copies diagnostics at the selected level and toasts success", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const { result } = renderHook(() => useDiagnosticsSection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.info.data).toEqual(INFO));
    await waitFor(() => expect(result.current.logs.data).toEqual(LOGS));

    act(() => {
      result.current.onLevelChange("ERROR");
    });
    await waitFor(() => expect(api.diagnosticsLogs).toHaveBeenCalledWith(200, "ERROR"));
    vi.mocked(api.diagnosticsLogs).mockClear();

    act(() => {
      result.current.onCopyDiagnostics();
    });

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Diagnostics copied — paste them into the report"),
    );
    expect(api.diagnosticsLogs).toHaveBeenCalledWith(200, "ERROR");
    expect(writeText).toHaveBeenCalledTimes(1);
    const bundle = writeText.mock.calls[0][0] as string;
    expect(bundle).toContain("app version: 1.2.3");
    expect(bundle).toContain("app.main: something broke");
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("toasts the clipboard warning when the clipboard API is unavailable", async () => {
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    const { result } = renderHook(() => useDiagnosticsSection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.info.data).toEqual(INFO));
    await waitFor(() => expect(result.current.logs.data).toEqual(LOGS));

    act(() => {
      result.current.onCopyDiagnostics();
    });

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "The clipboard needs https — select the lines above and copy them by hand.",
      ),
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("toasts copy failures with the Could not copy message", async () => {
    vi.mocked(api.diagnosticsLogs).mockReset();
    vi.mocked(api.diagnosticsLogs).mockResolvedValueOnce(LOGS).mockRejectedValueOnce(new Error("boom"));
    const { result } = renderHook(() => useDiagnosticsSection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.info.data).toEqual(INFO));
    await waitFor(() => expect(result.current.logs.data).toEqual(LOGS));

    act(() => {
      result.current.onCopyDiagnostics();
    });

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Could not copy: boom"));
    expect(toast.success).not.toHaveBeenCalled();
  });
});
