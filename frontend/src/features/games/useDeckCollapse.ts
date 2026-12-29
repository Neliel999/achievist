import { useEffect } from "react";

/**
 * A click anywhere outside the expanded deck's wrapper (marked with
 * data-deck-expanded) collapses the deck (clears ?deck=), not just a click
 * on the front card. Data attribute instead of a ref so it works on the
 * motion.div wrapper regardless of ref forwarding. It has to be "click", not
 * "pointerdown": on a touch screen a scroll gesture begins with a
 * pointerdown, so the press that scrolled the page away also collapsed the
 * fan that had just been expanded. A scroll never fires click.
 */
export function useDeckCollapse(expandedDeck: number | null, clearDeck: () => void) {
  useEffect(() => {
    if (expandedDeck === null) return;
    const onClick = (e: MouseEvent) => {
      const t = e.target as Element | null;
      if (t && t.closest("[data-deck-expanded]")) return;
      clearDeck();
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expandedDeck]);
}
