import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { FamilyUnlockEvent } from "../../types";

vi.mock("../../api", () => ({
  api: {
    familyActivity: vi.fn(),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useFamilyActivityFeed } = await import("./hooks");

const event = (name: string, at: string): FamilyUnlockEvent =>
  ({ achievement_name: name, unlocked_at: at }) as unknown as FamilyUnlockEvent;

// The feed's cursor and accumulated events live at module level; tests below
// assert on the accumulation that results, not on a reset per test.
describe("useFamilyActivityFeed", () => {
  beforeEach(() => {
    vi.mocked(api.familyActivity).mockReset();
  });

  it("accumulates events newest-first across fetches", async () => {
    vi.mocked(api.familyActivity)
      .mockResolvedValueOnce({ you_share: false,
        events: [event("old", "2026-12-01T00:00:00Z"), event("newer", "2026-12-02T00:00:00Z")],
      })
      .mockResolvedValueOnce({ you_share: false, events: [event("newest", "2026-12-03T00:00:00Z")] });

    const first = renderHook(() => useFamilyActivityFeed(), { wrapper: createQueryWrapper() });
    await waitFor(() =>
      expect(first.result.current.data?.map((e) => e.achievement_name)).toEqual(["newer", "old"]),
    );

    await first.result.current.refetch();
    await waitFor(() =>
      expect(first.result.current.data?.map((e) => e.achievement_name)).toEqual([
        "newest",
        "newer",
        "old",
      ]),
    );
    first.unmount();
  });

  it("runs a single request per interval no matter how many consumers mount", async () => {
    vi.mocked(api.familyActivity).mockResolvedValue({ you_share: false, events: [] });
    // one client for both consumers, as in the app
    const wrapper = createQueryWrapper();
    const a = renderHook(() => useFamilyActivityFeed(), { wrapper });
    const b = renderHook(() => useFamilyActivityFeed(), { wrapper });

    try {
      vi.useFakeTimers();
      await vi.advanceTimersByTimeAsync(0); // flush the shared initial fetch
      expect(api.familyActivity).toHaveBeenCalledTimes(1);

      await vi.advanceTimersByTimeAsync(45_000);
      expect(api.familyActivity).toHaveBeenCalledTimes(2); // one interval, two consumers

      await vi.advanceTimersByTimeAsync(45_000);
      expect(api.familyActivity).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
    a.unmount();
    b.unmount();
  });
});
