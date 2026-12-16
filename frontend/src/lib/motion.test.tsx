import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useMotionReduced } from "./motion";
import { useSettings, type MotionPref } from "../store/settingsStore";

// The OS prefers-reduced-motion query is simulated with a live mock (a
// getter), and change callbacks are captured from BOTH subscription APIs —
// addEventListener and the legacy addListener — so flipping the simulated OS
// setting updates every consumer regardless of which API it subscribed with.
let osReduced = false;
const changeListeners: Array<() => void> = [];

beforeEach(() => {
  vi.spyOn(window, "matchMedia").mockImplementation((query: string) =>
    ({
      get matches() {
        return osReduced && query.includes("prefers-reduced-motion");
      },
      media: query,
      onchange: null,
      addListener(cb: () => void) {
        changeListeners.push(cb);
      },
      removeListener() {},
      addEventListener(_type: string, cb: () => void) {
        changeListeners.push(cb);
      },
      removeEventListener() {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList,
  );
});

afterEach(() => {
  vi.restoreAllMocks();
  act(() => useSettings.getState().set({ motion: "full" }));
  osReduced = false;
});

const setOsReduced = (v: boolean) => {
  osReduced = v;
  // Fire without removing: listeners register once per matchMedia consumer
  // and stay valid for the whole file.
  act(() => {
    for (const cb of changeListeners) cb();
  });
};

const setPref = (motion: MotionPref) => act(() => useSettings.getState().set({ motion }));

describe("useMotionReduced", () => {
  it.each(["reduced", "off"] as const)('is true for the "%s" preference even when the OS allows motion', (pref) => {
    setOsReduced(false);
    setPref(pref);
    const { result } = renderHook(() => useMotionReduced());
    expect(result.current).toBe(true);
  });

  it('is true for the "full" preference when the OS requests reduced motion', () => {
    setOsReduced(true);
    setPref("full");
    const { result } = renderHook(() => useMotionReduced());
    expect(result.current).toBe(true);
  });

  it('is false for the "full" preference when the OS allows motion', () => {
    setOsReduced(false);
    setPref("full");
    const { result } = renderHook(() => useMotionReduced());
    expect(result.current).toBe(false);
  });

  it("follows the OS setting when it changes mid-session", async () => {
    setOsReduced(false);
    setPref("full");
    const { result } = renderHook(() => useMotionReduced());
    expect(result.current).toBe(false);
    setOsReduced(true);
    await waitFor(() => expect(result.current).toBe(true));
    setOsReduced(false);
    await waitFor(() => expect(result.current).toBe(false));
  });
});
