import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import type { HomeLayout, WidgetPrefs } from "../types";
import {
  DEFAULT_HOME_LAYOUT,
  moveWidget,
  normalizeHomeLayout,
  reorderWidgets,
  setWidgetPrefs,
  setWidgetVisibility,
  visibleWidgetIds,
} from "./registry";
import type { WidgetId } from "./types";

/**
 * Coalescing window for layout saves. Drag-and-drop and the picker fire a
 * change per interaction — a reorder by keyboard is three or four — and each
 * one is a PATCH. 400ms is long enough to fold a burst into one request and
 * short enough that a single edit still feels like it saved.
 */
const SAVE_DEBOUNCE_MS = 400;

/**
 * The Home dashboard's layout, and everything that mutates it.
 *
 * Rendering order is local state so a drag lands immediately; persistence is
 * a debounced PATCH to /api/profile. Two refs sit behind the state because
 * both of them are read from inside callbacks that fire after the render that
 * created them: `layoutRef` is what actually gets saved (the newest edit, not
 * the one captured when the timer was set) and `serverRef` is what a failed
 * save reverts to (the last layout the server confirmed, not a guess).
 */
export function useHomeLayout() {
  const toast = useToast();
  const [layout, setLayout] = useState<HomeLayout>(DEFAULT_HOME_LAYOUT);
  const [isCustomizing, setIsCustomizing] = useState(false);
  const [saving, setSaving] = useState(false);

  const layoutRef = useRef<HomeLayout>(DEFAULT_HOME_LAYOUT);
  const serverRef = useRef<HomeLayout>(DEFAULT_HOME_LAYOUT);
  const timer = useRef<number | undefined>(undefined);
  // "There are edits the server has not acknowledged yet" — the timer clears
  // it when the request goes out, so a response that arrives after a newer
  // edit can be recognised as stale and left alone.
  const dirty = useRef(false);

  useEffect(() => {
    let cancelled = false;
    api
      .profile()
      .then((p) => {
        if (cancelled) return;
        const next = normalizeHomeLayout(p?.home_layout);
        layoutRef.current = next;
        serverRef.current = next;
        setLayout(next);
      })
      // No toast: an unreadable profile means the default dashboard, which is
      // still a working page — shouting about it would be worse than it.
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // Leaving Home with an edit still inside the debounce window would drop it.
  // Flush it as a plain fire-and-forget request instead; if it fails there is
  // no page left to show a toast on, and the next visit shows the truth.
  useEffect(
    () => () => {
      window.clearTimeout(timer.current);
      if (dirty.current) api.updateHomeLayout(layoutRef.current).catch(() => {});
    },
    [],
  );

  const persist = useCallback(
    async (next: HomeLayout) => {
      try {
        const saved = await api.updateHomeLayout(next);
        const confirmed = normalizeHomeLayout(saved?.home_layout);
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
        toast.error("Couldn't save your Home layout — reverted to the last saved version.");
      } finally {
        setSaving(false);
      }
    },
    [toast],
  );

  const apply = useCallback(
    (next: HomeLayout) => {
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
    [persist],
  );

  const setVisible = useCallback(
    (id: WidgetId, visible: boolean) => apply(setWidgetVisibility(layoutRef.current, id, visible)),
    [apply],
  );
  const move = useCallback(
    (id: WidgetId, delta: -1 | 1) => apply(moveWidget(layoutRef.current, id, delta)),
    [apply],
  );
  const reorder = useCallback(
    (id: WidgetId, ontoId: WidgetId) => apply(reorderWidgets(layoutRef.current, id, ontoId)),
    [apply],
  );
  const reset = useCallback(() => apply({ ...DEFAULT_HOME_LAYOUT }), [apply]);
  const setPrefs = useCallback(
    (id: WidgetId, patch: WidgetPrefs) => apply(setWidgetPrefs(layoutRef.current, id, patch)),
    [apply],
  );

  return {
    layout,
    /** Widgets to render, in order — the layout minus anything hidden. */
    visibleIds: visibleWidgetIds(layout),
    isCustomizing,
    saving,
    startCustomizing: () => setIsCustomizing(true),
    stopCustomizing: () => setIsCustomizing(false),
    setVisible,
    move,
    reorder,
    reset,
    setPrefs,
  };
}
