import { useState } from "react";
import type { LibraryItem } from "../../types";
import { useToast } from "../../lib/toast";
import { useGroupGames, useUngroupGames } from "./hooks";
import { memberIds } from "./libraryItems";

/**
 * Grouping mode: cards are selected instead of opened, then grouped or
 * ungrouped in one go. A deck's front card stands for all of its members.
 */
export function useGameGrouping({ onStart }: { onStart?: () => void } = {}) {
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const toast = useToast();
  const groupGames = useGroupGames();
  const ungroupGames = useUngroupGames();

  const isSelected = (item: LibraryItem) => memberIds(item).every((id) => selected.has(id));

  function toggleSelected(item: LibraryItem) {
    const ids = memberIds(item);
    setSelected((prev) => {
      const next = new Set(prev);
      const allIn = ids.every((id) => next.has(id));
      ids.forEach((id) => (allIn ? next.delete(id) : next.add(id)));
      return next;
    });
  }

  function exitSelecting() {
    setSelecting(false);
    setSelected(new Set());
  }

  function toggleSelecting() {
    if (selecting) exitSelecting();
    else {
      onStart?.();
      setSelecting(true);
    }
  }

  async function applyGrouping(action: "group" | "ungroup") {
    const ids = [...selected];
    try {
      if (action === "group") {
        await groupGames.mutateAsync(ids);
        toast.success(`Grouped ${ids.length} games`);
      } else {
        await ungroupGames.mutateAsync(ids);
        toast.success(`Ungrouped ${ids.length} ${ids.length === 1 ? "game" : "games"}`);
      }
      exitSelecting();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  }

  return {
    selecting,
    selected,
    isSelected,
    toggleSelected,
    exitSelecting,
    toggleSelecting,
    applyGrouping,
  };
}
