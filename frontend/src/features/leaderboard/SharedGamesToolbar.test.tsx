import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SharedGamesToolbar } from "./SharedGamesToolbar";
import { SHARED_SORT_LABEL } from "./leaderboardModel";

function renderToolbar(over: Partial<Parameters<typeof SharedGamesToolbar>[0]> = {}) {
  const handlers = {
    onSearchChange: vi.fn(),
    onSortChange: vi.fn(),
    onPlatformChange: vi.fn(),
  };
  render(
    <SharedGamesToolbar
      search=""
      sort="gap"
      platform=""
      availablePlatforms={["steam", "xbox"]}
      {...handlers}
      {...over}
    />,
  );
  return handlers;
}

describe("SharedGamesToolbar", () => {
  it("renders the heading, search field, selects and copy", () => {
    renderToolbar();

    expect(screen.getByText("Games in Common")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Search games…")).toBeInTheDocument();
    expect(
      screen.getByText("Games two or more of you own, with who's furthest ahead on each."),
    ).toBeInTheDocument();
    expect(screen.getByRole("option", { name: `Sort: ${SHARED_SORT_LABEL.gap}` })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: `Sort: ${SHARED_SORT_LABEL.name}` })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "All platforms" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Steam" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Xbox" })).toBeInTheDocument();
  });

  it("reports search, sort and platform changes", () => {
    const handlers = renderToolbar();
    const [sortSelect, platformSelect] = screen.getAllByRole("combobox");

    fireEvent.change(screen.getByPlaceholderText("Search games…"), { target: { value: "hades" } });
    fireEvent.change(sortSelect, { target: { value: "recent" } });
    fireEvent.change(platformSelect, { target: { value: "steam" } });

    expect(handlers.onSearchChange).toHaveBeenCalledWith("hades");
    expect(handlers.onSortChange).toHaveBeenCalledWith("recent");
    expect(handlers.onPlatformChange).toHaveBeenCalledWith("steam");
  });
});
