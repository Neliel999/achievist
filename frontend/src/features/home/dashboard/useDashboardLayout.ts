import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useToast } from "../../../lib/toast";
import type { HomeLayout, WidgetPrefs } from "../../../types";
import {
  applyGridItems,
  gridItemsFor,
  moveWidget,
  normalizeLayout,
  reorderWidgets,
  sameLayout,
  setWidgetPrefs,
  setWidgetVisibility,
  visibleWidgetIds,
} from "./layout";
import type { WidgetDefinition } from "./types";

/**
 * Coalescing window for layout saves. Drag-and-drop and the picker fire a
 * change per interaction — a reorder by keyboard is three or four — and each
 * one is a PATCH. 400ms is long enough to fold a burst into one request and
 * short enough that a single edit still feels like it saved.
 */
const SAVE_DEBOUNCE_MS = 400;

export interface DashboardController<ID extends string> {
  layout: HomeLayout;
  /** Widgets to render, in order — the layout minus anything hidden. */
  visibleIds: ID[];
  isCustomizing: boolean;
  saving: boolean;
  startCustomizing: () => void;
  stopCustomizing: () => void;
  setVisible: (id: ID, visible: boolean) => void;
  move: (id: ID, delta: -1 | 1) => void;
  reorder: (id: ID, ontoId: ID) => void;
  /** Apply a drag/resize from the grid engine (positions become authoritative). */
  applyGrid: (items: { id: ID; x: number; y: number; w: number; h: number }[]) => void;
  reset: () => void;
  setPrefs: (id: ID, patch: WidgetPrefs) => void;
}

/**
 * A dashboard page's layout, and everything that mutates it — generic over
 * the page's widget ids so any page can run a customizable dashboard.
 *
 * Rendering order is local state so a drag lands immediately; persistence is
 * a debounced save through the injected `load`/`save` (the page's layout
 * column). Two refs sit behind the state because both of them are read from
 * inside callbacks that fire after the render that created them: `layoutRef`
 * is what actually gets saved (the newest edit, not the one captured when
 * the timer was set) and `serverRef` is what a failed save reverts to (the
 * last layout the server confirmed, not a guess).
 */
export function useDashboardLayout<ID extends string>({
  widgets,
  defaultLayout,
  load,
  save,
}: {
  /** The page's widget catalog; ids and default visibility come from here. */
  widgets: readonly WidgetDefinition<ID, any>[];
  defaultLayout: HomeLayout;
  load: () => Promise<HomeLayout | null | undefined>;
  save: (layout: HomeLayout) => Promise<HomeLayout | null | undefined>;
}): DashboardController<ID> {
  const toast = useToast();
  const [layout, setLayout] = useState<HomeLayout>(defaultLayout);
  const [isCustomizing, setIsCustomizing] = useState(false);
  const [saving, setSaving] = useState(false);

  const layoutRef = useRef<HomeLayout>(defaultLayout);
  const serverRef = useRef<HomeLayout>(defaultLayout);
  // The grid engine echoes its layout on mount; before the initial load has
  // resolved that echo is against the default layout, not the stored one, and
  // must not be mistaken for an edit and saved.
  const loadedRef = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  // "There are edits the server has not acknowledged yet" — the timer clears
  // it when the request goes out, so a response that arrives after a newer
  // edit can be recognised as stale and left alone.
  const dirty = useRef(false);

  const known = useMemo(() => widgets.map((w) => w.id), [widgets]);
  const normalize = useCallback(
    (raw: HomeLayout | null | undefined) => normalizeLayout(raw, widgets, defaultLayout),
    [widgets, defaultLayout],
  );
  // Materialize grid positions (shelf-pack the ones the layout lacks) — used
  // to recognise the engine's mount echo as a no-op: the echo always carries
  // positions, the stored layout may not, and that difference is not an edit.
  const materialize = useCallback(
    (l: HomeLayout): HomeLayout => applyGridItems(l, gridItemsFor(l, visibleWidgetIds(l, known))),
    [known],
  );

  useEffect(() => {
    let cancelled = false;
    load()
      .then((raw) => {
        if (cancelled) return;
        const next = normalize(raw);
        layoutRef.current = next;
        serverRef.current = next;
        loadedRef.current = true;
        setLayout(next);
      })
      // No toast: an unreadable layout means the default dashboard, which is
      // still a working page — shouting about it would be worse than it.
      .catch(() => {
        if (!cancelled) loadedRef.current = true;
      });
    return () => {
      cancelled = true;
    };
  }, [load, normalize, materialize]);

  // Leaving the page with an edit still inside the debounce window would drop
  // it. Flush it as a plain fire-and-forget request instead; if it fails there
  // is no page left to show a toast on, and the next visit shows the truth.
  useEffect(
    () => () => {
      window.clearTimeout(timer.current);
      if (dirty.current) void save(layoutRef.current).catch(() => {});
    },
    [save],
  );

  const persist = useCallback(
    async (next: HomeLayout) => {
      try {
        const saved = await save(next);
        const confirmed = normalize(saved);
        serverRef.current = confirmed;
        // Re-sync the UI only when nothing newer is pending: a slow response
        // must not undo an edit made while it was in flight.
        if (!dirty.current) {
          layoutRef.current = confirmed;
          setLayout(confirmed);
        }
      } catch {
        dirty.current = false;
        layoutRef.current = serverRef.current;
        setLayout(serverRef.current);
        toast.error("Couldn't save your dashboard layout — reverted to the last saved version.");
      } finally {
        setSaving(false);
      }
    },
    [save, normalize, toast],
  );

  const apply = useCallback(
    (next: HomeLayout) => {
      // Edits/echoes before the initial load resolves are ignored: the grid
      // mounts against the default layout while the stored one is in flight.
      if (!loadedRef.current) return;
      // The grid engine echoes the current layout back (with positions
      // materialized); that echo is not an edit and must not trigger a save.
      if (sameLayout(next, materialize(layoutRef.current))) return;
      layoutRef.current = next;
      setLayout(next);
      dirty.current = true;
      setSaving(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => {
        timer.current = undefined;
        dirty.current = false;
        void persist(layoutRef.current);
      }, SAVE_DEBOUNCE_MS);
    },
    [persist, materialize],
  );

  const setVisible = useCallback(
    (id: ID, visible: boolean) => apply(setWidgetVisibility(layoutRef.current, id, visible)),
    [apply],
  );
  const move = useCallback(
    (id: ID, delta: -1 | 1) => apply(moveWidget(layoutRef.current, id, delta, known)),
    [apply, known],
  );
  const reorder = useCallback(
    (id: ID, ontoId: ID) => apply(reorderWidgets(layoutRef.current, id, ontoId, known)),
    [apply, known],
  );
  const applyGrid = useCallback(
    (items: { id: ID; x: number; y: number; w: number; h: number }[]) =>
      apply(applyGridItems(layoutRef.current, items)),
    [apply],
  );
  const reset = useCallback(() => apply(normalize(defaultLayout)), [apply, normalize, defaultLayout]);
  const setPrefs = useCallback(
    (id: ID, patch: WidgetPrefs) => apply(setWidgetPrefs(layoutRef.current, id, patch)),
    [apply],
  );

  return {
    layout,
    visibleIds: visibleWidgetIds(layout, known),
    isCustomizing,
    saving,
    startCustomizing: () => setIsCustomizing(true),
    stopCustomizing: () => setIsCustomizing(false),
    setVisible,
    move,
    reorder,
    applyGrid,
    reset,
    setPrefs,
  };
}
