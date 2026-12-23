import type {
  Achievement,
  DismissGroupingResponse,
  GameDetail,
  GamesResponse,
  GroupingSuggestionsResponse,
  GroupResponse,
  ImportExophaseCatalogResponse,
  PsnConsolesResponse,
  RefreshGuideLinksResponse,
  UngroupResponse,
} from "../types";
import { get, idsQuery, send } from "./client";

export interface GamesQuery {
  sort?: string;
  platform?: string;
  console?: string;
  search?: string;
  completion?: string;
  page?: number;
  page_size?: number;
}

export const gamesApi = {
  games: (q: GamesQuery) => {
    const params = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
    });
    return get<GamesResponse>(`/api/games?${params.toString()}`);
  },

  psnConsoles: () => get<PsnConsolesResponse>("/api/psn/consoles"),
  // Group platform entries of the same game into one deck (and back apart).
  groupGames: (ids: number[]) => send<GroupResponse>(`/api/games/group?${idsQuery(ids)}`, "POST"),
  ungroupGames: (ids: number[]) => send<UngroupResponse>(`/api/games/ungroup?${idsQuery(ids)}`, "POST"),
  groupingSuggestions: () => get<GroupingSuggestionsResponse>("/api/games/grouping-suggestions"),
  dismissGroupingSuggestion: (ids: number[]) =>
    send<DismissGroupingResponse>(`/api/games/grouping-suggestions/dismiss?${idsQuery(ids)}`, "POST"),

  gameDetail: (id: number) => get<GameDetail>(`/api/games/${id}`),
  gameAchievements: (id: number) => get<Achievement[]>(`/api/games/${id}/achievements`),
  refreshGuideLinks: (id: number) =>
    send<RefreshGuideLinksResponse>(`/api/games/${id}/refresh-guide-links`, "POST"),
  // POST /api/games/{id}/import-exophase-catalog. Failures (no owner, no
  // Exophase match) come back as non-2xx and throw here — there is no `error`
  // field on the success body.
  importExophaseCatalog: (id: number, altTitle?: string) =>
    send<ImportExophaseCatalogResponse>(
      `/api/games/${id}/import-exophase-catalog`,
      "POST",
      altTitle ? { alt_title: altTitle } : undefined,
    ),
};
