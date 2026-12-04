import { Flame, Gamepad2, LayoutGrid, Medal, Target, Zap } from "lucide-react";
import { ChaseListWidget } from "./ChaseListWidget";
import { LastPlayedWidget } from "./LastPlayedWidget";
import { MilestonesWidget } from "./MilestonesWidget";
import { PlatformBreakdownWidget } from "./PlatformBreakdownWidget";
import { QuickWinsWidget } from "./QuickWinsWidget";
import { RecentUnlocksWidget } from "./RecentUnlocksWidget";
import type { WidgetDefinition, WidgetId } from "./types";
import type { HomeLayout, PlatformChart, WidgetPrefs, WidgetSettings } from "../types";

export type { WidgetContext, WidgetDefinition, WidgetId, WidgetSettingSpec, QuickWinItem } from "./types";

/** Dashboard grid geometry. Sizes are spans, not pixels, so they survive any
 * viewport; the server clamps to the same bounds (app/main.py HOME_GRID_COLS). */
export const GRID_COLS = 6;
export const MAX_W = 6;
export const MAX_H = 8;
export const DEFAULT_W = 6;
export const DEFAULT_H = 3;

/**
 * The Home dashboard's widget catalog.
 *
 * Ordered as a "most useful first" list — the picker follows this order, and
 * so does the fallback when a layout is missing or unreadable.
 *
 * The ids are the contract: app/main.py's HOME_WIDGET_IDS validates saved
 * layouts against the same set, so adding a panel means adding it to both.
 */
export const WIDGETS: WidgetDefinition[] = [
  {
    id: "milestones",
    title: "Milestones",
    description: "The latest achievement and mastered-game landmarks, plus what's next.",
    icon: <Medal size={14} />,
    defaultVisible: true,
    emptyHint: "No milestones reached yet.",
    // Brings its own two cards; a third frame around them would nest borders.
    framed: false,
    render: (ctx) => (ctx.milestones ? <MilestonesWidget {...ctx} /> : null),
  },
  {
    id: "quick-wins",
    title: "Quick wins",
    description: "Closest to done — the games a session or two away from 100%.",
    icon: <Zap size={14} />,
    defaultVisible: true,
    emptyHint: "Nothing in progress yet — start a game and its nearest completions show up here.",
    render: (ctx) => (ctx.quickWins.length > 0 ? <QuickWinsWidget {...ctx} /> : null),
  },
  {
    id: "chase-list",
    title: "Chase list",
    description: "Rarest locked achievements in the games you're playing right now.",
    icon: <Target size={14} />,
    defaultVisible: true,
    emptyHint: "Nothing to chase in your current games.",
    render: (ctx) => (ctx.chaseList.length > 0 ? <ChaseListWidget {...ctx} /> : null),
  },
  {
    id: "last-played",
    title: "Last played",
    description: "The game you had open last, with its completion so far.",
    icon: <Gamepad2 size={14} />,
    defaultVisible: false,
    emptyHint: "No play dates recorded yet.",
    settings: [
      { key: "count", kind: "number", label: "Games in the carousel", min: 1, max: 20, default: 5,
        hint: "How many of your last played games the widget cycles through" },
    ],
    render: (ctx, prefs) =>
      ctx.recentGames.length > 0 ? (
        <LastPlayedWidget
          {...ctx}
          count={prefs.settings?.count ?? 5}
          // wide enough to show the hero art instead of the compact row
          wide={(prefs.w ?? DEFAULT_W) >= 3}
        />
      ) : null,
  },
  {
    id: "recent-unlocks",
    title: "Recent unlocks",
    description: "The newest unlocks across the household.",
    icon: <Flame size={14} />,
    defaultVisible: false,
    emptyHint: "Nothing unlocked recently.",
    settings: [
      { key: "days", kind: "number", label: "Show last (days)", min: 1, max: 90, default: 7,
        hint: "Look-back window for the unlock feed" },
    ],
    render: (ctx, prefs) =>
      ctx.recentUnlocks.length > 0 ? (
        <RecentUnlocksWidget {...ctx} days={prefs.settings?.days ?? 7} />
      ) : null,
  },
  {
    id: "platform-breakdown",
    title: "Platform breakdown",
    description: "Completion per connected platform.",
    icon: <LayoutGrid size={14} />,
    defaultVisible: false,
    emptyHint: "No platforms synced yet.",
    settings: [
      {
        key: "chart",
        kind: "select",
        label: "Chart",
        default: "list" as PlatformChart,
        options: [
          { value: "list", label: "List (default)" },
          { value: "pie", label: "Pie chart" },
          { value: "donut", label: "Donut chart" },
          { value: "bar", label: "Bar graph" },
        ],
      },
    ],
    render: (ctx, prefs) =>
      ctx.byPlatform.length > 0 ? (
        <PlatformBreakdownWidget {...ctx} chart={prefs.settings?.chart ?? "list"} />
      ) : null,
  },
];

export const WIDGET_IDS: WidgetId[] = WIDGETS.map((w) => w.id);

export function widgetById(id: string): WidgetDefinition | undefined {
  return WIDGETS.find((w) => w.id === id);
}

/**
 * The dashboard Home had before it was customizable — the same panels, in
 * the same order. Both this and the server's DEFAULT_HOME_LAYOUT answer
 * "what does an untouched install look like"; the server's copy is what gets
 * written, this one is what gets rendered before (or without) a response.
 */
export const DEFAULT_HOME_LAYOUT: HomeLayout = {
  order: ["milestones", "quick-wins", "chase-list"],
  hidden: [],
};

/**
 * Coerce whatever came back from the server into something renderable.
 *
 * Everything here is defensive, because a stored layout outlives the code
 * that wrote it: ids that no longer exist are dropped, duplicates collapse,
 * `hidden` is narrowed to widgets that actually have a slot, and a widget
 * shipped after the layout was saved is appended if it's on by default.
 * A null/empty result falls back to DEFAULT_HOME_LAYOUT — an anonymous or
 * brand-new user gets the old Home page, not a blank one.
 */
export function normalizeHomeLayout(raw: HomeLayout | null | undefined): HomeLayout {
  if (!raw || (!raw.order?.length && !raw.hidden?.length)) return { ...DEFAULT_HOME_LAYOUT };

  const known = new Set<string>(WIDGET_IDS);
  const order: string[] = [];
  for (const id of raw.order ?? []) {
    if (known.has(id) && !order.includes(id)) order.push(id);
  }
  const hidden = (raw.hidden ?? []).filter((id) => order.includes(id));

  // A panel added in a later release, for a user whose layout predates it.
  for (const w of WIDGETS) {
    if (w.defaultVisible && !order.includes(w.id) && !hidden.includes(w.id)) order.push(w.id);
  }

  if (order.length === 0) return { ...DEFAULT_HOME_LAYOUT };
  const result: HomeLayout = { order, hidden };

  // Per-widget prefs (sizes + settings). The server is the strict validator on
  // save; here we just clamp to the same bounds so a hand-edited row or a
  // newer server value can never break rendering.
  const rawWidgets = (raw as HomeLayout).widgets;
  if (rawWidgets && typeof rawWidgets === "object" && !Array.isArray(rawWidgets)) {
    const norm: Record<string, WidgetPrefs> = {};
    for (const [id, prefs] of Object.entries(rawWidgets)) {
      if (!known.has(id) || !prefs || typeof prefs !== "object") continue;
      const entry: WidgetPrefs = {};
      if (Number.isInteger(prefs.w)) entry.w = Math.min(Math.max(prefs.w as number, 1), MAX_W);
      if (Number.isInteger(prefs.h)) entry.h = Math.min(Math.max(prefs.h as number, 1), MAX_H);
      const spec = WIDGETS.find((w) => w.id === id)?.settings ?? [];
      if (prefs.settings && typeof prefs.settings === "object") {
        const ns: WidgetSettings = {};
        for (const s of spec) {
          const v = prefs.settings[s.key];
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
export function widgetPrefs(layout: HomeLayout, id: WidgetId): WidgetPrefs {
  return layout.widgets?.[id] ?? {};
}

/** The widget's grid spans, clamped, with defaults for an untouched layout. */
export function widgetSpan(layout: HomeLayout, id: WidgetId): { w: number; h: number } {
  const prefs = widgetPrefs(layout, id);
  return {
    w: Number.isInteger(prefs.w) ? Math.min(Math.max(prefs.w as number, 1), MAX_W) : DEFAULT_W,
    h: Number.isInteger(prefs.h) ? Math.min(Math.max(prefs.h as number, 1), MAX_H) : DEFAULT_H,
  };
}

/** One setting with its spec default as fallback. */
export function widgetSetting<K extends "count" | "days" | "chart">(
  layout: HomeLayout,
  id: WidgetId,
  key: K,
): NonNullable<WidgetSettings[K]> | undefined {
  const spec = WIDGETS.find((w) => w.id === id)?.settings?.find((s) => s.key === key);
  const v = layout.widgets?.[id]?.settings?.[key];
  if (v !== undefined) return v as NonNullable<WidgetSettings[K]>;
  return spec?.default as NonNullable<WidgetSettings[K]> | undefined;
}

/** Merge a prefs patch for one widget into the layout (settings deep-merged,
 * undefined values dropped so the saved payload stays clean). */
export function setWidgetPrefs(layout: HomeLayout, id: WidgetId, patch: WidgetPrefs): HomeLayout {
  const current = layout.widgets?.[id] ?? {};
  const merged: WidgetPrefs = {
    ...current,
    ...patch,
    settings: { ...current.settings, ...patch.settings },
  };
  const clean: WidgetPrefs = {};
  if (merged.w !== undefined) clean.w = merged.w;
  if (merged.h !== undefined) clean.h = merged.h;
  if (merged.settings && Object.keys(merged.settings).length > 0) clean.settings = merged.settings;
  return { ...layout, widgets: { ...layout.widgets, [id]: clean } };
}

/** The widgets in render order, hidden ones removed. */
export function visibleWidgetIds(layout: HomeLayout): WidgetId[] {
  const hidden = new Set(layout.hidden);
  return layout.order.filter((id): id is WidgetId => !hidden.has(id) && WIDGET_IDS.includes(id as WidgetId));
}

/** Show or hide one widget, keeping its slot in `order` so unhiding restores it. */
export function setWidgetVisibility(layout: HomeLayout, id: WidgetId, visible: boolean): HomeLayout {
  const order = layout.order.includes(id) ? layout.order : [...layout.order, id];
  const hidden = layout.hidden.filter((h) => h !== id);
  return { order, hidden: visible ? hidden : [...hidden, id] };
}

/**
 * Move a widget one step up (`-1`) or down (`+1`) among the *visible* ones.
 *
 * It permutes the visible slots rather than swapping raw array neighbours: a
 * hidden widget sitting between two visible ones would otherwise swallow the
 * move, and pressing "up" would appear to do nothing.
 */
export function moveWidget(layout: HomeLayout, id: WidgetId, delta: -1 | 1): HomeLayout {
  const visible = visibleWidgetIds(layout);
  const from = visible.indexOf(id);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= visible.length) return layout;
  const reordered = [...visible];
  reordered[from] = visible[to];
  reordered[to] = id;
  return { ...layout, order: rewriteVisibleSlots(layout, reordered) };
}

/** Drop `id` onto `ontoId`, taking its place in the visible order. */
export function reorderWidgets(layout: HomeLayout, id: WidgetId, ontoId: WidgetId): HomeLayout {
  if (id === ontoId) return layout;
  const visible = visibleWidgetIds(layout);
  const from = visible.indexOf(id);
  const to = visible.indexOf(ontoId);
  if (from < 0 || to < 0) return layout;
  const reordered = [...visible];
  reordered.splice(from, 1);
  reordered.splice(to, 0, id);
  return { ...layout, order: rewriteVisibleSlots(layout, reordered) };
}

/**
 * Write the visible sequence back into the visible slots of `order`, leaving
 * hidden widgets pinned exactly where they were.
 */
function rewriteVisibleSlots(layout: HomeLayout, visible: WidgetId[]): string[] {
  const hidden = new Set(layout.hidden);
  let next = 0;
  return layout.order.map((w) => (hidden.has(w) ? w : visible[next++] ?? w));
}
