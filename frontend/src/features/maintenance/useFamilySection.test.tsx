import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { User, UserListItem } from "../../types";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));

vi.mock("../../lib/toast", () => ({ useToast: () => toast }));

vi.mock("../../api", () => ({
  api: {
    users: vi.fn(),
    createUser: vi.fn(),
    deleteUser: vi.fn(),
  },
}));

const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useFamilySection } = await import("./useFamilySection");

const ALICE: UserListItem = {
  id: 1,
  username: "alice",
  display_name: "Alice",
  is_admin: true,
  avatar_url: null,
  created_at: "2026-01-01T00:00:00Z",
  share_stats: true,
};

const CREATED: User = {
  id: 2,
  username: "bob",
  display_name: "Bob Smith",
  is_admin: false,
  avatar_url: null,
  created_at: "2026-01-02T00:00:00Z",
};

function submitEvent() {
  return { preventDefault: vi.fn() } as unknown as React.FormEvent;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.users).mockResolvedValue([ALICE]);
  vi.mocked(api.createUser).mockResolvedValue(CREATED);
  vi.mocked(api.deleteUser).mockResolvedValue(undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useFamilySection", () => {
  it("adds a user with trimmed username/display name and raw password, then resets the form", async () => {
    const { result } = renderHook(() => useFamilySection(), { wrapper: createQueryWrapper() });

    act(() => {
      result.current.onUsernameChange("  bob  ");
      result.current.onDisplayNameChange("  Bob Smith  ");
      result.current.onPasswordChange("  spacedpass  ");
    });

    const event = submitEvent();
    act(() => {
      result.current.onAddUser(event);
    });

    expect(event.preventDefault).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(api.createUser).toHaveBeenCalledWith({
        username: "bob",
        password: "  spacedpass  ",
        display_name: "Bob Smith",
      }),
    );

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("bob can now log in"));
    expect(result.current.username).toBe("");
    expect(result.current.displayName).toBe("");
    expect(result.current.password).toBe("");
  });

  it("omits display_name when only whitespace is entered and reports create errors", async () => {
    vi.mocked(api.createUser).mockRejectedValueOnce(new Error("username taken"));
    const { result } = renderHook(() => useFamilySection(), { wrapper: createQueryWrapper() });

    act(() => {
      result.current.onUsernameChange("bob");
      result.current.onDisplayNameChange("   ");
      result.current.onPasswordChange("longenough");
    });
    act(() => {
      result.current.onAddUser(submitEvent());
    });

    await waitFor(() => expect(api.createUser).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.createUser).mock.calls[0][0].display_name).toBeUndefined();
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("username taken"));
    expect(toast.success).not.toHaveBeenCalled();
    expect(result.current.username).toBe("bob");
    expect(result.current.password).toBe("longenough");
  });

  it("confirms with the username (not display name) before deleting and cancels when declined", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    const { result } = renderHook(() => useFamilySection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.users.data).toEqual([ALICE]));

    act(() => {
      result.current.onRemove(ALICE);
    });

    expect(confirmSpy).toHaveBeenCalledWith(
      "Delete alice's account? Their games, achievements, and connected accounts go with it.",
    );
    expect(api.deleteUser).not.toHaveBeenCalled();
  });

  it("deletes a user after confirmation and reports success", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { result } = renderHook(() => useFamilySection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.users.data).toEqual([ALICE]));

    act(() => {
      result.current.onRemove(ALICE);
    });

    await waitFor(() => expect(api.deleteUser).toHaveBeenCalledWith(1));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("alice deleted"));
  });

  it("reports delete errors", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.deleteUser).mockRejectedValueOnce(new Error("cannot delete last admin"));
    const { result } = renderHook(() => useFamilySection(), { wrapper: createQueryWrapper() });
    await waitFor(() => expect(result.current.users.data).toEqual([ALICE]));

    act(() => {
      result.current.onRemove(ALICE);
    });

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("cannot delete last admin"));
  });
});
