import type { LibraryItem } from "../../types";

export function itemKey(item: LibraryItem): string {
  return item.type === "deck" ? `deck-${item.canonical_game_id}` : `game-${item.platform_game_id}`;
}

export function memberIds(item: LibraryItem): number[] {
  return item.type === "deck" ? item.members.map((m) => m.platform_game_id) : [item.platform_game_id];
}
