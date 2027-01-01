import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { FamilyUnlockEvent } from "../../types";
import { ActivityFeedCard } from "./ActivityFeedCard";

const event = (over: Partial<FamilyUnlockEvent> = {}): FamilyUnlockEvent => ({
  achievement_name: "Feed toast",
  avatar_url: null,
  display_name: null,
  game_name: "Some Game",
  icon_url: null,
  is_you: false,
  platform: "steam",
  platform_game_id: 1,
  points: 10,
  unlocked_at: new Date(Date.now() - 125 * 60 * 1000).toISOString(),
  user_id: 2,
  username: "bob",
  ...over,
});

describe("ActivityFeedCard", () => {
  it("renders the heading and empty-state copy when there are no events", () => {
    render(<ActivityFeedCard events={[]} />);

    expect(screen.getByText("Family Activity")).toBeInTheDocument();
    expect(
      screen.getByText("No recent activity yet — achievements will show up here as they're unlocked."),
    ).toBeInTheDocument();
  });

  it("renders each event with name fallbacks and relative time", () => {
    render(
      <ActivityFeedCard
        events={[
          event({ achievement_name: null, unlocked_at: new Date(Date.now() - 125 * 60 * 1000).toISOString() }),
          event({
            achievement_name: "Second",
            is_you: true,
            display_name: "Alice",
            username: "alice",
            unlocked_at: new Date(Date.now() - 65 * 60 * 1000).toISOString(),
          }),
        ]}
      />,
    );

    expect(screen.getByText("Achievement unlocked")).toBeInTheDocument();
    expect(screen.getByText("bob · Some Game")).toBeInTheDocument();
    expect(screen.getByText("about 2h ago")).toBeInTheDocument();
    expect(screen.getByText("about 1h ago")).toBeInTheDocument();
    expect(screen.getByText("Second")).toBeInTheDocument();
    expect(screen.getByText("You · Some Game")).toBeInTheDocument();
    expect(screen.queryByText(/No recent activity yet/)).not.toBeInTheDocument();
  });

  it("prefers display_name over username, and renders duplicate timestamps as separate rows", () => {
    const at = "2026-12-01T00:00:00Z";
    render(
      <ActivityFeedCard
        events={[
          event({ achievement_name: "One", display_name: "Bob", username: "bob", unlocked_at: at }),
          event({ achievement_name: "Two", display_name: "Bob", username: "bob", unlocked_at: at }),
        ]}
      />,
    );

    expect(screen.getByText("One")).toBeInTheDocument();
    expect(screen.getByText("Two")).toBeInTheDocument();
    expect(screen.getAllByText("Bob · Some Game")).toHaveLength(2);
  });
});
