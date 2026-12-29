import { describe, expect, it } from "vitest";
import type { Achievement, GameDetail } from "../../types";
import { deriveGameDetailViewModel, filterAchievements } from "./gameDetailViewModel";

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
  name: "Alpha",
  description: null,
  icon_url: null,
  points: 10,
  rarity_pct: 41,
  guide_url: null,
  unlocked: true,
  unlocked_at: null,
  ...over,
});

describe("deriveGameDetailViewModel", () => {
  it("prefers portrait art through the image proxy and filters empty HLTB parts", () => {
    const view = deriveGameDetailViewModel(
      game({
        portrait_cover_url: "https://cdn2.steamgriddb.com/portrait.png",
        sgdb_cover_url: "https://cdn2.steamgriddb.com/landscape.png",
        completion_pct: 40.4,
        hltb_main: 12,
        hltb_extra: -1,
        hltb_complete: 30,
      }),
    );

    expect(view.art).toBe(
      "/api/img?url=https%3A%2F%2Fcdn2.steamgriddb.com%2Fportrait.png",
    );
    expect(view.pct).toBe(40);
    expect(view.storeUrl).toBe("https://store.steampowered.com/app/app-7");
    expect(view.storeUrlIsSearch).toBe(false);
    expect(view.hltbParts).toEqual([
      ["Main", "12h"],
      ["Completionist", "30h"],
    ]);
  });

  it("flags search-style store fallbacks and leaves unknown platforms without a store link", () => {
    const xbox = deriveGameDetailViewModel(game({ platform: "xbox", name: "Halo" }));
    expect(xbox.storeUrl).toBe(
      "https://www.xbox.com/en-us/search/results/games?q=Halo",
    );
    expect(xbox.storeUrlIsSearch).toBe(true);

    const unknown = deriveGameDetailViewModel(game({ platform: "mystery" }));
    expect(unknown.storeUrl).toBeNull();
    expect(unknown.storeUrlIsSearch).toBe(false);
  });
});

describe("filterAchievements", () => {
  it("returns nothing before data loads and leaves the source array untouched when sorting", () => {
    expect(filterAchievements(undefined, "", "all", "name")).toEqual([]);

    const source = [
      ach({ platform_ach_id: "b", name: "Beta" }),
      ach({ platform_ach_id: "a", name: "Alpha" }),
    ];
    const sorted = filterAchievements(source, "", "all", "name");

    expect(sorted.map((a) => a.name)).toEqual(["Alpha", "Beta"]);
    expect(source.map((a) => a.name)).toEqual(["Beta", "Alpha"]);
  });

  it("matches the search against both name and description", () => {
    const source = [
      ach({ platform_ach_id: "a", name: "Alpha", description: null }),
      ach({ platform_ach_id: "b", name: "Beta", description: "Secret ending" }),
    ];

    expect(filterAchievements(source, "alpha", "all", "default").map((a) => a.platform_ach_id)).toEqual(["a"]);
    expect(filterAchievements(source, "SECRET", "all", "default").map((a) => a.platform_ach_id)).toEqual(["b"]);
  });
});
