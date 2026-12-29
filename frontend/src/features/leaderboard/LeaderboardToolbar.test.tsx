import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { LeaderboardToolbar } from "./LeaderboardToolbar";
import { SORT_LABEL, WINDOW_LABEL } from "./leaderboardModel";

function renderToolbar(over: Partial<Parameters<typeof LeaderboardToolbar>[0]> = {}) {
  const handlers = {
    onSortChange: vi.fn(),
    onWindowChange: vi.fn(),
    onPlatformChange: vi.fn(),
  };
  render(
    <LeaderboardToolbar
      sort="achievist_points"
      timeWindow="all"
      platform=""
      availablePlatforms={["steam", "xbox"]}
      {...handlers}
      {...over}
    />,
  );
  return handlers;
}

describe("LeaderboardToolbar", () => {
  it("renders the heading, selects and platform options", () => {
    renderToolbar();

    expect(screen.getByText("Leaderboard")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: `Sort: ${SORT_LABEL.achievist_points}` })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: WINDOW_LABEL.all })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: WINDOW_LABEL.week })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "All platforms" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Steam" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Xbox" })).toBeInTheDocument();
  });

  it("appends the time-window sentence only when a window is selected", () => {
    const { unmount } = render(
      <LeaderboardToolbar
        sort="achievist_points"
        timeWindow="all"
        platform=""
        availablePlatforms={[]}
        onSortChange={vi.fn()}
        onWindowChange={vi.fn()}
        onPlatformChange={vi.fn()}
      />,
    );
    expect(
      screen.queryByText(/Games played\/completed and Milestone Points always reflect all-time/),
    ).not.toBeInTheDocument();
    unmount();

    renderToolbar({ timeWindow: "week" });
    expect(
      screen.getByText(/Games played\/completed and Milestone Points always reflect all-time/),
    ).toBeInTheDocument();
  });

  it("reports the selected sort, window and platform", () => {
    const handlers = renderToolbar();
    const [sortSelect, windowSelect, platformSelect] = screen.getAllByRole("combobox");

    fireEvent.change(sortSelect, { target: { value: "games_played" } });
    fireEvent.change(windowSelect, { target: { value: "month" } });
    fireEvent.change(platformSelect, { target: { value: "xbox" } });

    expect(handlers.onSortChange).toHaveBeenCalledWith("games_played");
    expect(handlers.onWindowChange).toHaveBeenCalledWith("month");
    expect(handlers.onPlatformChange).toHaveBeenCalledWith("xbox");
  });
});
