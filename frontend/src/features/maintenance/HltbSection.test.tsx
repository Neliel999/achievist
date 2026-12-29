import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));

vi.mock("../../lib/toast", () => ({ useToast: () => toast }));

vi.mock("../../api", () => ({
  api: { hltbRefresh: vi.fn() },
}));

const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { useHltbSection } = await import("./useHltbSection");
const { HltbSection } = await import("./HltbSection");

function Harness() {
  const { refreshing, onRefresh } = useHltbSection();
  return <HltbSection refreshing={refreshing} onRefresh={onRefresh} />;
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("HltbSection", () => {
  it("renders the section and calls onRefresh from the button", () => {
    const onRefresh = vi.fn();
    render(<HltbSection refreshing={false} onRefresh={onRefresh} />);

    expect(screen.getByText("Time to Beat")).toBeInTheDocument();
    expect(screen.getByText(/HowLongToBeat data from scratch/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /refresh time to beat/i }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("shows Starting… and disables the button while refreshing", () => {
    render(<HltbSection refreshing={true} onRefresh={vi.fn()} />);

    const button = screen.getByRole("button", { name: /starting…/i });
    expect(button).toBeDisabled();
    expect(screen.queryByRole("button", { name: /refresh time to beat/i })).not.toBeInTheDocument();
  });

  it("keeps the button busy for 1500ms after a successful refresh", async () => {
    vi.useFakeTimers();
    vi.mocked(api.hltbRefresh).mockResolvedValue({ status: "ok" });
    render(<Harness />, { wrapper: createQueryWrapper() });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /refresh time to beat/i }));
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(toast.info).toHaveBeenCalledWith(
      "Time-to-beat refresh started — this can take a few minutes for a large library.",
    );
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1499);
    });
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByRole("button", { name: /refresh time to beat/i })).toBeEnabled();
  });

  it("keeps the button busy for 1500ms after a failed refresh and toasts the error", async () => {
    vi.useFakeTimers();
    vi.mocked(api.hltbRefresh).mockRejectedValue(new Error("hltb down"));
    render(<Harness />, { wrapper: createQueryWrapper() });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /refresh time to beat/i }));
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(toast.error).toHaveBeenCalledWith("hltb down");
    expect(toast.info).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1499);
    });
    expect(screen.getByRole("button", { name: /starting…/i })).toBeDisabled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByRole("button", { name: /refresh time to beat/i })).toBeEnabled();
  });
});
