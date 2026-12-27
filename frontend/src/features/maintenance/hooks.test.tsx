import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Diagnostics, DiagnosticsLogs } from "../../types";

vi.mock("../../api", () => ({
  api: {
    diagnosticsLogs: vi.fn(),
  },
}));

// imported after the mock so the module under test picks up the stub
const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useCopyDiagnostics } = await import("./hooks");

const INFO: Diagnostics = {
  version: "1.2.3",
  python: "3.12.16",
  platform: "linux",
  log_buffer_size: 1,
  log_buffer_capacity: 500,
};

const LOGS: DiagnosticsLogs = {
  buffer_size: 1,
  buffer_capacity: 500,
  count: 1,
  lines: [
    { time: "2026-12-25 10:00:00", level: "WARNING", logger: "app.main", message: "something broke" },
  ],
};

const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

beforeEach(() => {
  vi.mocked(api.diagnosticsLogs).mockReset();
  vi.mocked(api.diagnosticsLogs).mockResolvedValue(LOGS);
});

afterEach(() => {
  window.history.replaceState({}, "", "/");
  if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
  else delete (navigator as unknown as Record<string, unknown>).clipboard;
});

describe("useCopyDiagnostics", () => {
  it("copies only the pathname in the bundle, never the URL's query string", async () => {
    window.history.replaceState({}, "", "/maintenance?code=super-secret-auth-code");
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    const { result, unmount } = renderHook(() => useCopyDiagnostics(), {
      wrapper: createQueryWrapper(),
    });

    await act(async () => {
      const warning = await result.current.mutateAsync({ level: "WARNING", info: INFO });
      expect(warning).toBeNull();
    });

    // the query string really was on the page while the bundle was built
    expect(window.location.pathname).toBe("/maintenance");
    expect(window.location.search).toBe("?code=super-secret-auth-code");

    expect(writeText).toHaveBeenCalledTimes(1);
    const bundle = writeText.mock.calls[0][0] as string;
    expect(bundle.split("\n").find((line) => line.startsWith("page: "))).toBe("page: /maintenance");
    expect(bundle).not.toContain("super-secret-auth-code");
    expect(bundle).not.toContain("?code=");
    expect(bundle).toContain("app version: 1.2.3");
    expect(bundle).toContain("app.main: something broke");
    unmount();
  });
});
