import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import { GameAchievementsToolbar } from "./GameAchievementsToolbar";

type Props = ComponentProps<typeof GameAchievementsToolbar>;

function setup(over: Partial<Props> = {}) {
  const props: Props = {
    search: "",
    onSearchChange: vi.fn(),
    status: "all",
    onStatusChange: vi.fn(),
    sort: "default",
    onSortChange: vi.fn(),
    canRefreshGuides: false,
    onRefreshGuides: vi.fn(),
    refreshing: false,
    canImportCatalog: false,
    onImportCatalog: vi.fn(),
    importing: false,
    ...over,
  };
  render(<GameAchievementsToolbar {...props} />);
  return props;
}

describe("GameAchievementsToolbar", () => {
  it("forwards search, status and sort changes", () => {
    const props = setup();

    fireEvent.change(screen.getByPlaceholderText("Search achievements…"), { target: { value: "first" } });
    expect(props.onSearchChange).toHaveBeenCalledWith("first");

    const [statusSelect, sortSelect] = screen.getAllByRole("combobox");
    fireEvent.change(statusSelect, { target: { value: "locked" } });
    expect(props.onStatusChange).toHaveBeenCalledWith("locked");

    expect(within(sortSelect).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Default",
      "Rarity (rarest first)",
      "Points (highest first)",
      "Name (A-Z)",
      "Unlock date (most recent)",
    ]);
    fireEvent.change(sortSelect, { target: { value: "rarity" } });
    expect(props.onSortChange).toHaveBeenCalledWith("rarity");
  });

  it("hides the refresh and import actions unless enabled", () => {
    setup({ canRefreshGuides: false, canImportCatalog: false });

    expect(screen.queryByRole("button", { name: /refresh guide links/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /import full catalog/i })).toBeNull();
  });

  it("triggers refresh and import callbacks", () => {
    const props = setup({ canRefreshGuides: true, canImportCatalog: true });

    fireEvent.click(screen.getByRole("button", { name: /refresh guide links/i }));
    fireEvent.click(screen.getByRole("button", { name: /import full catalog/i }));

    expect(props.onRefreshGuides).toHaveBeenCalledTimes(1);
    expect(props.onImportCatalog).toHaveBeenCalledTimes(1);
  });

  it("disables the actions and animates them while pending", () => {
    setup({
      canRefreshGuides: true,
      canImportCatalog: true,
      refreshing: true,
      importing: true,
    });

    const refresh = screen.getByRole("button", { name: /refresh guide links/i });
    expect(refresh).toBeDisabled();
    expect(refresh.querySelector("svg")).toHaveClass("animate-spin");
    const importButton = screen.getByRole("button", { name: /import full catalog/i });
    expect(importButton).toBeDisabled();
    expect(importButton.querySelector("svg")).toHaveClass("animate-pulse");
  });
});
