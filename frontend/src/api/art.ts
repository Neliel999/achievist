import type { SgdbSearchResponse } from "../types";
import { get, send } from "./client";

export const artApi = {
  // SGDB art search (per-game art overrides below)
  sgdbSearch: (q: string) => get<SgdbSearchResponse>(`/api/sgdb-search?q=${encodeURIComponent(q)}`),
  // Per-game art overrides (cover | portrait | icon); empty url resets
  artSet: (platformGameId: number, field: "cover" | "portrait" | "icon", url: string) =>
    send<{ status: string }>(
      `/api/art-set?platform_game_id=${platformGameId}&field=${field}&url=${encodeURIComponent(url)}`,
      "POST",
    ),
  sgdbRefresh: (force: boolean) => send<{ status: string }>(`/api/sgdb-refresh?force=${force}`, "POST"),
  hltbRefresh: () => send<{ status: string }>("/api/hltb-refresh", "POST"),
};
