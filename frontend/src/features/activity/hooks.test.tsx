import { renderHook, waitFor } from "@testing-library/react";
import { useQueryClient } from "@tanstack/react-query";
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

describe("useFamilyActivityFeed", () => {
  beforeEach(() => {
    vi.mocked(api.familyActivity).mockReset();
  });

  it("accumulates events newest-first in the query cache across fetches", async () => {
    vi.mocked(api.familyActivity)
      .mockResolvedValueOnce({
        you_share: false,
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
    // the second fetch's cursor is the newest cached event, not module state
    expect(api.familyActivity).toHaveBeenLastCalledWith("2026-12-02T00:00:00Z");
    first.unmount();
  });

  it("runs one request per interval when a non-polling consumer mounts mid-interval", async () => {
    vi.mocked(api.familyActivity).mockResolvedValue({ you_share: false, events: [] });
    // one client for all consumers, as in the app
    const wrapper = createQueryWrapper();
    // the app shell: the only observer with an interval
    const shell = renderHook(() => useFamilyActivityFeed(), { wrapper });

    try {
      vi.useFakeTimers();
      await vi.advanceTimersByTimeAsync(0); // shared initial fetch
      expect(api.familyActivity).toHaveBeenCalledTimes(1);

      await vi.advanceTimersByTimeAsync(20_000); // mid-interval, no tick yet
      expect(api.familyActivity).toHaveBeenCalledTimes(1);

      // the leaderboard page: reads the feed without an interval of its own
      const page = renderHook(() => useFamilyActivityFeed(false), { wrapper });
      await vi.advanceTimersByTimeAsync(0); // its mount refetch (data is stale)
      expect(api.familyActivity).toHaveBeenCalledTimes(2);

      // the mount refetch restarts the interval phase (the timer re-arms when
      // the shared query's fetch completes), so the next tick is ~45 s after
      // the page's mount refetch — and there is still only ONE per interval
      await vi.advanceTimersByTimeAsync(45_500); // t≈65s: the next tick
      expect(api.familyActivity).toHaveBeenCalledTimes(3);

      await vi.advanceTimersByTimeAsync(45_000); // t≈110s: still exactly one
      expect(api.familyActivity).toHaveBeenCalledTimes(4);
      await vi.advanceTimersByTimeAsync(45_000); // t≈155s: and one more
      expect(api.familyActivity).toHaveBeenCalledTimes(5);
      page.unmount();
    } finally {
      vi.useRealTimers();
    }
    shell.unmount();
  });

  it("never interval-fetches when every consumer passes false", async () => {
    vi.mocked(api.familyActivity).mockResolvedValue({ you_share: false, events: [] });
    const view = renderHook(() => useFamilyActivityFeed(false), { wrapper: createQueryWrapper() });
    try {
      vi.useFakeTimers();
      await vi.advanceTimersByTimeAsync(0);
      expect(api.familyActivity).toHaveBeenCalledTimes(1);

      await vi.advanceTimersByTimeAsync(90_000);
      expect(api.familyActivity).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
    view.unmount();
  });

  it("resets its cursor when the cache is cleared (logout)", async () => {
    const wrapper = createQueryWrapper();
    vi.mocked(api.familyActivity)
      .mockResolvedValueOnce({
        you_share: false,
        events: [event("old", "2026-12-01T00:00:00Z")],
      })
      .mockResolvedValue({ you_share: false, events: [] });
    const feed = renderHook(() => useFamilyActivityFeed(false), { wrapper });
    const client = renderHook(() => useQueryClient(), { wrapper });
    await waitFor(() => expect(feed.result.current.isSuccess).toBe(true));
    expect(api.familyActivity).toHaveBeenLastCalledWith("");

    // AuthGate's endSession does exactly this on logout/401
    client.result.current.clear();
    await feed.result.current.refetch();
    expect(api.familyActivity).toHaveBeenLastCalledWith("");
    client.unmount();
    feed.unmount();
  });
});
