import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));

vi.mock("../../lib/toast", () => ({ useToast: () => toast }));

vi.mock("../../api", () => ({
  api: { sgdbRefresh: vi.fn() },
}));

const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useCoversSection } = await import("./useCoversSection");
const { CoversSection } = await import("./CoversSection");

function Harness() {
  const { refreshing, onRefresh } = useCoversSection();
  return <CoversSection refreshing={refreshing} onRefresh={onRefresh} />;
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("CoversSection", () => {
  it("renders the section and calls onRefresh from the button", () => {
    const onRefresh = vi.fn();
    render(<CoversSection refreshing={false} onRefresh={onRefresh} />);

    expect(screen.getByText("Cover Art")).toBeInTheDocument();
    expect(screen.getByText(/manually\s+chosen cover.*get overwritten too/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /refresh all covers/i }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("shows Starting… and disables the button while refreshing", () => {
    render(<CoversSection refreshing={true} onRefresh={vi.fn()} />);

    const button = screen.getByRole("button", { name: /starting…/i });
    expect(button).toBeDisabled();
    expect(screen.queryByRole("button", { name: /refresh all covers/i })).not.toBeInTheDocument();
  });

  it("keeps the button busy for 1500ms after a successful refresh", async () => {
    vi.useFakeTimers();
    vi.mocked(api.sgdbRefresh).mockResolvedValue({ status: "ok" });
    render(<Harness />, { wrapper: createQueryWrapper() });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /refresh all covers/i }));
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(toast.info).toHaveBeenCalledWith(
      "Cover refresh started — this can take a few minutes for a large library.",
    );
    expect(api.sgdbRefresh).toHaveBeenCalledWith(true);
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1499);
    });
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByRole("button", { name: /refresh all covers/i })).toBeEnabled();
  });

  it("keeps the button busy for 1500ms after a failed refresh and toasts the error", async () => {
    vi.useFakeTimers();
    vi.mocked(api.sgdbRefresh).mockRejectedValue(new Error("sgdb down"));
    render(<Harness />, { wrapper: createQueryWrapper() });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /refresh all covers/i }));
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(toast.error).toHaveBeenCalledWith("sgdb down");
    expect(toast.info).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1499);
    });
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByRole("button", { name: /refresh all covers/i })).toBeEnabled();
  });
});
