import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { LeaderboardEntry } from "../../types";
import { LeaderboardRows, RankBadge } from "./LeaderboardRows";

const entry = (over: Partial<LeaderboardEntry> = {}): LeaderboardEntry => ({
  achievements_unlocked: 12,
  achievist_points: 420,
  avatar_url: null,
  display_name: "Alice",
  games_completed: 1,
  games_played: 3,
  milestone_points: 50,
  user_id: 1,
  username: "alice",
  ...over,
});

describe("RankBadge", () => {
  it("shows a crown for the first three ranks and a one-based number after", () => {
    const { container, unmount } = render(<RankBadge rank={0} />);
    expect(container.querySelectorAll("svg")).toHaveLength(1);
    expect(screen.queryByText("1")).not.toBeInTheDocument();
    unmount();

    render(<RankBadge rank={2} />);
    expect(screen.queryByText("3")).not.toBeInTheDocument();

    const fourth = render(<RankBadge rank={3} />);
    expect(fourth.getByText("4")).toBeInTheDocument();
  });
});

describe("LeaderboardRows", () => {
  it("shows the you_share banner only when sharing is off", () => {
    const { unmount } = render(
      <LeaderboardRows entries={[entry()]} highlight="achievist_points" youShare={false} />,
    );
    expect(screen.getByText(/You're not sharing your stats yet/)).toBeInTheDocument();
    unmount();

    render(<LeaderboardRows entries={[entry()]} highlight="achievist_points" youShare />);
    expect(screen.queryByText(/You're not sharing your stats yet/)).not.toBeInTheDocument();
  });

  it("shows the empty-state copy when there are no entries", () => {
    render(<LeaderboardRows entries={[]} highlight="achievist_points" youShare />);

    expect(
      screen.getByText("No data yet — connect and sync a platform to get on the board."),
    ).toBeInTheDocument();
  });

  it("renders entries in the given order with the selected metric headline", () => {
    const entries = [
      entry({ user_id: 1, display_name: "Alice", username: "alice", achievist_points: 420, games_played: 3 }),
      entry({
        user_id: 2,
        display_name: null,
        username: "bob",
        achievist_points: 250,
        milestone_points: 90,
        games_played: 2,
        achievements_unlocked: 5,
      }),
    ];
    const { rerender } = render(
      <LeaderboardRows entries={entries} highlight="achievist_points" youShare />,
    );

    expect(screen.getByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("bob")).toBeInTheDocument();
    expect(screen.getByText("420")).toBeInTheDocument();
    expect(screen.getAllByText("Achievist Pts")).toHaveLength(2);
    expect(screen.getByText("12 unlocked")).toBeInTheDocument();
    expect(screen.getByText("5 unlocked")).toBeInTheDocument();

    rerender(<LeaderboardRows entries={entries} highlight="milestone_points" youShare />);
    expect(screen.getAllByText("Milestone Pts")).toHaveLength(2);
    expect(screen.getByText("90")).toBeInTheDocument();

    rerender(<LeaderboardRows entries={entries} highlight="games_played" youShare />);
    expect(screen.getAllByText("Games played")).toHaveLength(2);
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });
});
