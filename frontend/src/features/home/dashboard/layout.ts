import type { HomeLayout, WidgetPrefs, WidgetSettings } from "../../../types";
import type { WidgetDefinition } from "./types";

/** Dashboard grid geometry. Sizes are spans, not pixels, so they survive any
 * viewport; the server clamps to the same bounds (app/main.py HOME_GRID_*). */
export const GRID_COLS = 6;
export const MAX_W = 6;
export const MAX_H = 8;
export const MAX_Y = 63;
export const DEFAULT_W = 6;
export const DEFAULT_H = 3;

/** Layout schema version, mirrored by app/main.py LAYOUT_SCHEMA_VERSION.
 * v2 adds each widget's grid position (x, y); layouts saved before v2 are
 * shelf-packed from `order` when they lack one. */
export const LAYOUT_SCHEMA_VERSION = 2;

/** A widget's resolved place on the grid. */
export interface GridPos {
  x: number;
  y: number;
  w: number;
  h: number;
}

const clampInt = (v: unknown, lo: number, hi: number): number | undefined =>
  Number.isInteger(v) ? Math.min(Math.max(v as number, lo), hi) : undefined;

/**
 * Coerce whatever came back from the server into something renderable.
 *
 * Everything here is defensive, because a stored layout outlives the code
 * that wrote it: ids that no longer exist are dropped, duplicates collapse,
 * `hidden` is narrowed to widgets that actually have a slot, and a widget
 * shipped after the layout was saved is appended if it's on by default.
 * A null/empty result falls back to `fallback` — an anonymous or brand-new
 * user gets the page's shipped dashboard, not a blank one.
 */
export function normalizeLayout<ID extends string>(
  raw: HomeLayout | null | undefined,
  widgets: readonly WidgetDefinition<ID, any>[],
  fallback: HomeLayout,
): HomeLayout {
  if (!raw || (!raw.order?.length && !raw.hidden?.length)) return { ...fallback, version: LAYOUT_SCHEMA_VERSION };

  const known = new Set<string>(widgets.map((w) => w.id));
  const order: string[] = [];
  for (const id of raw.order ?? []) {
    if (known.has(id) && !order.includes(id)) order.push(id);
  }
  const hidden = (raw.hidden ?? []).filter((id) => order.includes(id));

  // A panel added in a later release, for a user whose layout predates it.
  for (const w of widgets) {
    if (w.defaultVisible && !order.includes(w.id) && !hidden.includes(w.id)) order.push(w.id);
  }

  if (order.length === 0) return { ...fallback, version: LAYOUT_SCHEMA_VERSION };
  const result: HomeLayout = { order, hidden, version: LAYOUT_SCHEMA_VERSION };

  // Per-widget prefs (position + sizes + settings). The server is the strict
  // validator on save; here we just clamp to the same bounds so a hand-edited
  // row or a newer server value can never break rendering.
  const rawWidgets = raw.widgets;
  if (rawWidgets && typeof rawWidgets === "object" && !Array.isArray(rawWidgets)) {
    const norm: Record<string, WidgetPrefs> = {};
    for (const [id, prefs] of Object.entries(rawWidgets)) {
      if (!known.has(id) || !prefs || typeof prefs !== "object") continue;
      const entry: WidgetPrefs = {};
      const x = clampInt(prefs.x, 0, GRID_COLS - 1);
      const y = clampInt(prefs.y, 0, MAX_Y);
      const w = clampInt(prefs.w, 1, MAX_W);
      const h = clampInt(prefs.h, 1, MAX_H);
      if (x !== undefined) entry.x = x;
      if (y !== undefined) entry.y = y;
      if (w !== undefined) entry.w = w;
      if (h !== undefined) entry.h = h;
      const spec = widgets.find((w) => w.id === id)?.settings ?? [];
      if (prefs.settings && typeof prefs.settings === "object") {
        const ns: WidgetSettings = {};
        for (const s of spec) {
          const v = prefs.settings[s.key as keyof WidgetSettings];
          if (v === undefined) continue;
          if (s.kind === "number" && Number.isInteger(v)) {
            (ns as Record<string, unknown>)[s.key] = Math.min(Math.max(v as number, s.min), s.max);
          } else if (s.kind === "select" && s.options.some((o) => o.value === v)) {
            (ns as Record<string, unknown>)[s.key] = v;
          }
        }
        if (Object.keys(ns).length > 0) entry.settings = ns;
      }
      if (Object.keys(entry).length > 0) norm[id] = entry;
    }
    if (Object.keys(norm).length > 0) result.widgets = norm;
  }
  return result;
}

/** This widget's stored prefs (empty object when never customized). */
export function widgetPrefs(layout: HomeLayout, id: string): WidgetPrefs {
  return layout.widgets?.[id] ?? {};
}

/** The widget's grid spans, clamped, with defaults for an untouched layout. */
export function widgetSpan(layout: HomeLayout, id: string): { w: number; h: number } {
  const prefs = widgetPrefs(layout, id);
  return {
    w: clampInt(prefs.w, 1, MAX_W) ?? DEFAULT_W,
    h: clampInt(prefs.h, 1, MAX_H) ?? DEFAULT_H,
  };
}

/**
 * Resolve every visible widget's grid cell for the drag engine.
 *
 * Widgets with a stored position (schema v2) keep it; the rest — a layout
 * saved before positions existed — are shelf-packed in render order with
 * the default span, the same packing the server applies on read/save, so a
 * v1 layout renders exactly where the server would have put it.
 */
export function gridItemsFor(layout: HomeLayout, ids: string[]): (GridPos & { id: string })[] {
  const items: (GridPos & { id: string })[] = [];
  let cursorX = 0;
  let cursorY = 0;
  let rowH = 0;
  for (const id of ids) {
    const prefs = widgetPrefs(layout, id);
    const w = clampInt(prefs.w, 1, MAX_W) ?? DEFAULT_W;
    const h = clampInt(prefs.h, 1, MAX_H) ?? DEFAULT_H;
    if (Number.isInteger(prefs.x) && Number.isInteger(prefs.y)) {
      items.push({ id, x: prefs.x as number, y: prefs.y as number, w, h });
      continue;
    }
    if (cursorX + w > GRID_COLS) {
      cursorX = 0;
      cursorY += rowH;
      rowH = 0;
    }
    items.push({ id, x: cursorX, y: cursorY, w, h });
    cursorX += w;
    rowH = Math.max(rowH, h);
  }
  return items;
}

/**
 * Fold an engine layout (the items after a drag/resize) back into the stored
 * layout: every moved widget gets its x/y/w/h written, and `order` becomes
 * the visual top-to-bottom, left-to-right sequence (hidden widgets keep
 * their relative order at the end — their position lives in their prefs).
 */
export function applyGridItems(
  layout: HomeLayout,
  items: { id: string; x: number; y: number; w: number; h: number }[],
): HomeLayout {
  const widgets: Record<string, WidgetPrefs> = { ...(layout.widgets ?? {}) };
  for (const it of items) {
    const prev = widgets[it.id] ?? {};
    widgets[it.id] = { ...prev, x: it.x, y: it.y, w: it.w, h: it.h };
  }
  const visible = new Set(items.map((i) => i.id));
  const sorted = [...items]
    .sort((a, b) => a.y - b.y || a.x - b.x || items.findIndex((i) => i.id === a.id) - items.findIndex((i) => i.id === b.id))
    .map((i) => i.id);
  const hiddenTail = layout.order.filter((id) => !visible.has(id));
  return { ...layout, order: [...sorted, ...hiddenTail], widgets };
}

/** Structural equality, so an engine echo of the current layout is a no-op. */
export function sameLayout(a: HomeLayout, b: HomeLayout): boolean {
  return JSON.stringify(normalizeForCompare(a)) === JSON.stringify(normalizeForCompare(b));
}

function normalizeForCompare(l: HomeLayout): HomeLayout {
  const widgets: Record<string, WidgetPrefs> = {};
  for (const [id, p] of Object.entries(l.widgets ?? {})) {
    const entry: WidgetPrefs = {};
    for (const k of ["x", "y", "w", "h"] as const) {
      if (p[k] !== undefined) entry[k] = p[k];
    }
    if (p.settings && Object.keys(p.settings).length > 0) {
      entry.settings = Object.fromEntries(Object.entries(p.settings).sort(([a], [b]) => a.localeCompare(b)));
    }
    widgets[id] = entry;
  }
  return {
    version: l.version ?? LAYOUT_SCHEMA_VERSION,
    order: [...(l.order ?? [])],
    hidden: [...(l.hidden ?? [])],
    ...(Object.keys(widgets).length > 0 ? { widgets } : {}),
  };
}

/** Merge a prefs patch for one widget into the layout (settings deep-merged,
 * undefined values dropped so the saved payload stays clean). */
export function setWidgetPrefs(layout: HomeLayout, id: string, patch: WidgetPrefs): HomeLayout {
  const current = layout.widgets?.[id] ?? {};
  const merged: WidgetPrefs = {
    ...current,
    ...patch,
    settings: { ...current.settings, ...patch.settings },
  };
  const clean: WidgetPrefs = {};
  if (merged.x !== undefined) clean.x = merged.x;
  if (merged.y !== undefined) clean.y = merged.y;
  if (merged.w !== undefined) clean.w = merged.w;
  if (merged.h !== undefined) clean.h = merged.h;
  if (merged.settings && Object.keys(merged.settings).length > 0) clean.settings = merged.settings;
  return { ...layout, widgets: { ...layout.widgets, [id]: clean } };
}

/** The widgets in render order, hidden ones removed. */
export function visibleWidgetIds<ID extends string>(
  layout: HomeLayout,
  known: readonly ID[],
): ID[] {
  const hidden = new Set(layout.hidden);
  return layout.order.filter((id): id is ID => !hidden.has(id) && (known as readonly string[]).includes(id));
}

/** Show or hide one widget, keeping its slot in `order` so unhiding restores it. */
export function setWidgetVisibility<ID extends string>(layout: HomeLayout, id: ID, visible: boolean): HomeLayout {
  const order = layout.order.includes(id) ? layout.order : [...layout.order, id];
  const hidden = layout.hidden.filter((h) => h !== id);
  return { ...layout, order, hidden: visible ? hidden : [...hidden, id] };
}

/**
 * Move a widget one step up (`-1`) or down (`+1`) in the visible sequence,
 * as a swap of grid positions with its visual neighbour — the drag engine
 * owns placement, so the keyboard path has to move cells, not array slots.
 */
export function moveWidget<ID extends string>(
  layout: HomeLayout,
  id: ID,
  delta: -1 | 1,
  known: readonly ID[],
): HomeLayout {
  const visible = visibleWidgetIds(layout, known);
  const items = gridItemsFor(layout, visible).sort((a, b) => a.y - b.y || a.x - b.x);
  const from = items.findIndex((i) => i.id === id);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= items.length) return layout;
  const swapped = [...items];
  const a = swapped[from];
  const b = swapped[to];
  swapped[from] = { ...b, id: a.id };
  swapped[to] = { ...a, id: b.id };
  // positions swapped: a now sits at b's cell and vice versa
  return applyGridItems(layout, swapped);
}

/** Drop `id` onto `ontoId`'s cell, swapping the two (the card-drag equivalent). */
export function reorderWidgets<ID extends string>(
  layout: HomeLayout,
  id: ID,
  ontoId: ID,
  known: readonly ID[],
): HomeLayout {
  if (id === ontoId) return layout;
  const visible = visibleWidgetIds(layout, known);
  const items = gridItemsFor(layout, visible);
  const a = items.find((i) => i.id === id);
  const b = items.find((i) => i.id === ontoId);
  if (!a || !b) return layout;
  return applyGridItems(
    layout,
    items.map((it) =>
      it.id === id
        ? { id, x: b.x, y: b.y, w: it.w, h: it.h }
        : it.id === ontoId
          ? { id: ontoId, x: a.x, y: a.y, w: it.w, h: it.h }
          : it,
    ),
  );
}
