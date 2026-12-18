import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AchievementSearchResult } from "../../types";

vi.mock("../../api", () => ({
  api: {
    searchAchievements: vi.fn(),
  },
}));

// imported after the mock so AchievementsPage picks up the stub
const { api } = await import("../../api");
const { AchievementsPage } = await import("./AchievementsPage");

const ACH = {
  platform_game_id: 9,
  platform_ach_id: "abc",
  platform: "xbox",
  name: "Hollow Victory",
  description: "Win once",
  game_name: "Some Other Game",
  icon_url: null,
  sgdb_cover_url: null,
  game_icon_url: null,
  rarity_pct: 1.2,
  unlocked: true,
  unlocked_at: "2026-01-02T03:04:05Z",
  guide_url: null,
} as unknown as AchievementSearchResult;

beforeEach(() => vi.clearAllMocks());

describe("AchievementsPage", () => {
  it("renders each achievement row as a real link to its game", async () => {
    // unlocked, so no GuideLink chip — the row link is the only link on the page
    vi.mocked(api.searchAchievements).mockResolvedValue({
      total: 1,
      page: 1,
      achievements: [ACH],
    } as never);
    render(
      <MemoryRouter>
        <AchievementsPage />
      </MemoryRouter>,
    );

    const row = await screen.findByRole("link", { name: /hollow victory/i });
    expect(row.tagName).toBe("A");
    expect(row.getAttribute("href")).toBe("/games/9");
  });

  it("keeps the guide chip outside the row link on locked achievements", async () => {
    // locked, so the GuideLink chip renders too — it must be a sibling of
    // the row link, never nested inside it (<a> cannot descend from <a>)
    vi.mocked(api.searchAchievements).mockResolvedValue({
      total: 1,
      page: 1,
      achievements: [{ ...ACH, unlocked: false, unlocked_at: null }],
    } as never);
    render(
      <MemoryRouter>
        <AchievementsPage />
      </MemoryRouter>,
    );

    // the row's accessible name carries the description; the guide's doesn't
    const row = await screen.findByRole("link", { name: /win once/i });
    expect(row.getAttribute("href")).toBe("/games/9");
    const guide = screen.getByRole("link", { name: /guide for hollow victory/i });
    expect(row.contains(guide)).toBe(false);
    expect(row.closest("li")!.contains(guide)).toBe(true);
    expect(guide.getAttribute("target")).toBe("_blank");
  });
});
