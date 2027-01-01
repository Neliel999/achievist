import type { Achievement, GameDetail } from "../../types";
import { bannerArt } from "../../lib/art";
import { fmtHours } from "../../lib/format";
import { imgUrl } from "../../lib/imgUrl";
import { PLATFORM_META } from "../../lib/platforms";

export type StatusFilter = "all" | "unlocked" | "locked";
export type SortKey = "default" | "name" | "rarity" | "points" | "unlocked_at";

export const SORTS: { key: SortKey; label: string }[] = [
  { key: "default", label: "Default" },
  { key: "rarity", label: "Rarity (rarest first)" },
  { key: "points", label: "Points (highest first)" },
  { key: "name", label: "Name (A-Z)" },
  { key: "unlocked_at", label: "Unlock date (most recent)" },
];

/** [label, value] pair for one How Long To Beat estimate that has a figure. */
export type HltbPart = [label: string, value: string];

// The full-page art backdrop lives in the shell-level RouteBackdrop, which
// cross-fades between games and frees <main> from the no-transform constraint.
// bannerArt here is only for the header thumbnail.
export function deriveGameDetailViewModel(game: GameDetail) {
  const art = imgUrl(bannerArt(game));
  const pct = Math.round(game.completion_pct);
  const storeMeta = PLATFORM_META[game.platform];
  const storeUrl = storeMeta?.storeUrl ? storeMeta.storeUrl(game) : null;
  const storeUrlIsSearch = storeMeta?.storeUrlIsSearch ?? false;
  const hltbCandidates: [string, string | null][] = [
    ["Main", fmtHours(game.hltb_main)],
    ["Main + Extra", fmtHours(game.hltb_extra)],
    ["Completionist", fmtHours(game.hltb_complete)],
  ];
  const hltbParts = hltbCandidates.filter((part): part is HltbPart => Boolean(part[1]));
  return { art, pct, storeUrl, storeUrlIsSearch, hltbParts };
}

export function filterAchievements(
  achs: Achievement[] | undefined,
  search: string,
  status: StatusFilter,
  sort: SortKey,
): Achievement[] {
  if (!achs) return [];
  const q = search.trim().toLowerCase();
  let list = achs.filter((a) => {
    if (status === "unlocked" && !a.unlocked) return false;
    if (status === "locked" && a.unlocked) return false;
    if (q && !`${a.name ?? ""} ${a.description ?? ""}`.toLowerCase().includes(q)) return false;
    return true;
  });
  list = [...list];
  switch (sort) {
    case "name":
      list.sort((a, b) => (a.name ?? a.platform_ach_id).localeCompare(b.name ?? b.platform_ach_id));
      break;
    case "rarity":
      list.sort((a, b) => (a.rarity_pct ?? 101) - (b.rarity_pct ?? 101));
      break;
    case "points":
      list.sort((a, b) => (b.points ?? 0) - (a.points ?? 0));
      break;
    case "unlocked_at":
      list.sort((a, b) => (b.unlocked_at ?? "").localeCompare(a.unlocked_at ?? ""));
      break;
  }
  return list;
}
