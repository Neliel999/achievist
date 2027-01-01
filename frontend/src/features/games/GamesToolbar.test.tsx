import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GamesToolbar } from "./GamesToolbar";
import type { GamesToolbarProps } from "./GamesToolbar";
import { platformLabel } from "../../lib/platforms";

function baseProps(overrides: Partial<GamesToolbarProps> = {}): GamesToolbarProps {
  return {
    sort: "recent",
    completion: "",
    platform: "",
    consoleFilter: "",
    search: "",
    view: "grid",
    selecting: false,
    suggestionCount: 0,
    platforms: ["gog", "steam"],
    psnConsoles: [],
    onSortChange: vi.fn(),
    onCompletionChange: vi.fn(),
    onPlatformChange: vi.fn(),
    onConsoleChange: vi.fn(),
    onSearchChange: vi.fn(),
    onViewChange: vi.fn(),
    onToggleSelecting: vi.fn(),
    onShowSuggestions: vi.fn(),
    ...overrides,
  };
}

describe("GamesToolbar", () => {
  it("renders the filter options and fires callbacks with the chosen values", () => {
    const props = baseProps();
    render(<GamesToolbar {...props} />);

    const sortGroup = screen.getByRole("group", { name: "Sort games" });
    expect(within(sortGroup).getByRole("button", { name: "Recent" })).toHaveAttribute("aria-pressed", "true");
    expect(within(sortGroup).getByRole("button", { name: "Completion" })).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(within(sortGroup).getByRole("button", { name: "Completion" }));
    expect(props.onSortChange).toHaveBeenCalledWith("completion");

    const selects = screen.getAllByRole("combobox");
    const completionSelect = selects[0];
    expect(within(completionSelect).getByRole("option", { name: "All" })).toBeInTheDocument();
    expect(within(completionSelect).getByRole("option", { name: "In progress" })).toBeInTheDocument();
    expect(within(completionSelect).getByRole("option", { name: "Completed" })).toBeInTheDocument();
    expect(within(completionSelect).getByRole("option", { name: "Not started" })).toBeInTheDocument();
    fireEvent.change(completionSelect, { target: { value: "completed" } });
    expect(props.onCompletionChange).toHaveBeenCalledWith("completed");

    const platformSelect = selects[1];
    expect(within(platformSelect).getByRole("option", { name: "All platforms" })).toBeInTheDocument();
    expect(within(platformSelect).getByRole("option", { name: platformLabel("gog") })).toBeInTheDocument();
    expect(within(platformSelect).getByRole("option", { name: platformLabel("steam") })).toBeInTheDocument();
    fireEvent.change(platformSelect, { target: { value: "steam" } });
    expect(props.onPlatformChange).toHaveBeenCalledWith("steam");

    fireEvent.change(screen.getByPlaceholderText("Search games…"), { target: { value: "hades" } });
    expect(props.onSearchChange).toHaveBeenCalledWith("hades");

    const viewGroup = screen.getByRole("group", { name: "View" });
    expect(within(viewGroup).getByRole("button", { name: "Grid view" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(viewGroup).getByRole("button", { name: "List view" }));
    expect(props.onViewChange).toHaveBeenCalledWith("list");
  });

  it("shows the PSN console select and selection/suggestion controls through props", () => {
    const props = baseProps({
      platform: "psn",
      consoleFilter: "PS5",
      selecting: true,
      suggestionCount: 2,
      psnConsoles: ["PS5", "PS4"],
    });
    render(<GamesToolbar {...props} />);

    const consoleSelect = screen.getAllByRole("combobox")[2];
    expect(within(consoleSelect).getByRole("option", { name: "All consoles" })).toBeInTheDocument();
    expect(within(consoleSelect).getByRole("option", { name: "PS4" })).toBeInTheDocument();
    expect(consoleSelect).toHaveValue("PS5");
    fireEvent.change(consoleSelect, { target: { value: "PS4" } });
    expect(props.onConsoleChange).toHaveBeenCalledWith("PS4");

    const stopSelecting = screen.getByTitle("Stop selecting");
    expect(stopSelecting).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(stopSelecting);
    expect(props.onToggleSelecting).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "2 suggestions" }));
    expect(props.onShowSuggestions).toHaveBeenCalledTimes(1);
  });
});
