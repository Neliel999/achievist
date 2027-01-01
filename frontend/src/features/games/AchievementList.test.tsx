import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Achievement, GameDetail } from "../../types";
import { AchievementList } from "./AchievementList";

const game = (over: Partial<GameDetail> = {}): GameDetail => ({
  platform_game_id: 7,
  linked_account_id: 1,
  platform: "steam",
  platform_app_id: "app-7",
  name: "Some Game",
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  guide_url: null,
  igdb_cover_url: null,
  playtime_minutes: null,
  earned_achievements: 0,
  total_achievements: 0,
  completion_pct: 0,
  last_played_at: null,
  hltb_main: null,
  hltb_extra: null,
  hltb_complete: null,
  rarity_summary: [],
  total_points: 0,
  portrait_cover_url: null,
  ...over,
});

const ach = (over: Partial<Achievement> = {}): Achievement => ({
  platform_ach_id: "a1",
  name: "First Steps",
  description: null,
  icon_url: null,
  points: 10,
  rarity_pct: 41,
  guide_url: null,
  unlocked: true,
  unlocked_at: "2026-01-01T00:00:00Z",
  ...over,
});

describe("AchievementList", () => {
  it("shows the empty state when no achievement details are stored", () => {
    render(<AchievementList game={game()} achs={[]} visibleAchs={[]} />);

    expect(screen.getByText("No achievement details stored.")).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("shows the filter empty state when achievements exist but none are visible", () => {
    render(<AchievementList game={game()} achs={[ach()]} visibleAchs={[]} />);

    expect(screen.getByText("No achievements match your filters.")).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("renders unlocked and locked rows with rarity, unlock date and a locked-only guide chip", () => {
    const unlocked = ach({
      platform_ach_id: "a1",
      name: "First Steps",
      description: "Win once",
      rarity_pct: 41,
      unlocked: true,
      unlocked_at: "2026-01-01T00:00:00Z",
    });
    const locked = ach({
      platform_ach_id: "a2",
      name: "Still Locked",
      description: null,
      rarity_pct: 2,
      unlocked: false,
      unlocked_at: null,
    });
    const { container } = render(
      <AchievementList game={game()} achs={[unlocked, locked]} visibleAchs={[unlocked, locked]} />,
    );

    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("First Steps")).toBeInTheDocument();
    expect(screen.getByText("Win once")).toBeInTheDocument();
    expect(screen.getByText("41%")).toHaveClass("text-emerald-400");
    expect(screen.getByText("2%")).toHaveClass("text-fuchsia-400");
    expect(screen.getByText(/01 Jan 2026/)).toBeInTheDocument();

    const chip = screen.getByRole("link", { name: "Open the guide for Still Locked" });
    expect(chip).toHaveAttribute("href", "https://truesteamachievements.com/game/Some-Game/achievements");
    expect(screen.queryByRole("link", { name: /First Steps/ })).toBeNull();
    expect(container.querySelector("svg.lucide-lock")).not.toBeNull();
  });

  it("renders achievement icons through the image proxy and falls back to the trophy icon", () => {
    const withIcon = ach({
      platform_ach_id: "a1",
      name: "With Icon",
      icon_url: "https://cdn2.steamgriddb.com/icon.png",
      unlocked: false,
      unlocked_at: null,
    });
    const withoutIcon = ach({
      platform_ach_id: "a2",
      name: null,
      rarity_pct: null,
      unlocked: true,
    });
    const { container } = render(
      <AchievementList game={game()} achs={[withIcon, withoutIcon]} visibleAchs={[withIcon, withoutIcon]} />,
    );

    const img = container.querySelector("img");
    expect(img).not.toBeNull();
    expect(img).toHaveAttribute("src", "/api/img?url=https%3A%2F%2Fcdn2.steamgriddb.com%2Ficon.png");
    expect(img).toHaveClass("grayscale");
    expect(screen.getByText("a2")).toBeInTheDocument();
    expect(container.querySelectorAll("svg.lucide-trophy")).toHaveLength(1);
  });
});
