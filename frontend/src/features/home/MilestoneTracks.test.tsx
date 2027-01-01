import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { MilestoneEntry, MilestonesResponse, MilestoneTrack } from "../../types";
import { MilestoneTracks } from "./MilestoneTracks";

const entry = (over: Partial<MilestoneEntry> = {}): MilestoneEntry => ({
  threshold: 1,
  tier: "bronze",
  points: 10,
  reached_at: "2025-01-01T00:00:00Z",
  achievement_name: null,
  game_name: "Some Game",
  platform: "steam",
  icon_url: null,
  ...over,
});

const track = (over: Partial<MilestoneTrack> = {}): MilestoneTrack => ({
  reached: [],
  next: { threshold: 100, current: 0, remaining: 100, tier: "bronze", points: 100 },
  points_earned: 0,
  ...over,
});

const milestones = (over: Partial<MilestonesResponse> = {}): MilestonesResponse => ({
  achievements: track(),
  mastered: track(),
  ...over,
});

describe("MilestoneTracks", () => {
  it("renders both tracks with the latest landmark and progress to the next one", () => {
    render(
      <MilestoneTracks
        milestones={milestones({
          achievements: track({
            reached: [entry({ threshold: 25, tier: "silver", points: 250, game_name: "Latest Game" })],
            next: { threshold: 50, current: 30, remaining: 20, tier: "gold", points: 500 },
            points_earned: 360,
          }),
        })}
        onOpenAchievements={vi.fn()}
      />,
    );

    expect(screen.getByText("Achievement milestones")).toBeInTheDocument();
    expect(screen.getByText("Mastered-game milestones")).toBeInTheDocument();
    expect(screen.getByText("25")).toBeInTheDocument();
    expect(screen.getByText("50")).toBeInTheDocument();
    expect(screen.getByText("20 to go")).toBeInTheDocument();
    expect(screen.getByText("360 pts")).toBeInTheDocument();
  });

  it("uses singular and plural unit wording from the reached threshold", () => {
    render(
      <MilestoneTracks
        milestones={milestones({
          achievements: track({ reached: [entry({ threshold: 1 })] }),
          mastered: track({ reached: [entry({ threshold: 5 })] }),
        })}
        onOpenAchievements={vi.fn()}
      />,
    );

    expect(screen.getByText("achievement")).toBeInTheDocument();
    expect(screen.queryByText("achievements")).not.toBeInTheDocument();
    expect(screen.getByText("games mastered")).toBeInTheDocument();
  });

  it("marks a milestone reached within the last 30 days as New", () => {
    const fiveDaysAgo = new Date(Date.now() - 5 * 86_400_000).toISOString();
    render(
      <MilestoneTracks
        milestones={milestones({
          achievements: track({ reached: [entry({ threshold: 10, reached_at: fiveDaysAgo })] }),
        })}
        onOpenAchievements={vi.fn()}
      />,
    );

    expect(screen.getByText("New")).toBeInTheDocument();
  });

  it("does not mark an old milestone as New", () => {
    render(
      <MilestoneTracks
        milestones={milestones({
          achievements: track({ reached: [entry({ threshold: 10 })] }),
        })}
        onOpenAchievements={vi.fn()}
      />,
    );

    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("keeps older milestones collapsed behind the History toggle and toggles them", async () => {
    const onOpenAchievements = vi.fn();
    render(
      <MilestoneTracks
        milestones={milestones({
          achievements: track({
            reached: [
              entry({ threshold: 25, tier: "silver", points: 250, achievement_name: "The Big One" }),
              entry({ threshold: 10, achievement_name: "Midway", game_name: "Older Game" }),
              entry({ threshold: 1 }),
            ],
          }),
        })}
        onOpenAchievements={onOpenAchievements}
      />,
    );

    expect(screen.getByText(/The Big One/)).toBeInTheDocument();
    expect(screen.queryByText(/Midway/)).not.toBeInTheDocument();

    const toggle = screen.getByRole("button", { name: /history/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Midway · Older Game/)).toBeInTheDocument();
    expect(screen.getByText("+250")).toBeInTheDocument();
    expect(onOpenAchievements).not.toHaveBeenCalled();

    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/Midway/)).not.toBeInTheDocument();
  });

  it("opens Achievements from the card overlay button", async () => {
    const onOpenAchievements = vi.fn();
    render(<MilestoneTracks milestones={milestones()} onOpenAchievements={onOpenAchievements} />);

    await userEvent.click(
      screen.getByRole("button", { name: /open achievement milestones in achievements/i }),
    );

    expect(onOpenAchievements).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("button", { name: /open mastered-game milestones in achievements/i }),
    ).toBeInTheDocument();
  });
});
