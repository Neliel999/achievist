import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HltbSection } from "./HltbSection";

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
});
