import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CoversSection } from "./CoversSection";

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
});
