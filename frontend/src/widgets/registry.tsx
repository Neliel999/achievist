import { Flame, Gamepad2, LayoutGrid, Medal, Target, Zap } from "lucide-react";
import { ChaseListWidget } from "./ChaseListWidget";
import { LastPlayedWidget } from "./LastPlayedWidget";
import { MilestonesWidget } from "./MilestonesWidget";
import { PlatformBreakdownWidget } from "./PlatformBreakdownWidget";
import { QuickWinsWidget } from "./QuickWinsWidget";
import { RecentUnlocksWidget } from "./RecentUnlocksWidget";
import type { WidgetDefinition, WidgetId } from "./types";
import type { HomeLayout } from "../types";

export type { WidgetContext, WidgetDefinition, WidgetId, QuickWinItem } from "./types";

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
    render: (ctx) => (ctx.lastPlayed ? <LastPlayedWidget {...ctx} /> : null),
  },
  {
    id: "recent-unlocks",
    title: "Recent unlocks",
    description: "The newest unlocks across the household.",
    icon: <Flame size={14} />,
    defaultVisible: false,
    emptyHint: "Nothing unlocked recently.",
    render: (ctx) => (ctx.recentUnlocks.length > 0 ? <RecentUnlocksWidget {...ctx} /> : null),
  },
  {
    id: "platform-breakdown",
    title: "Platform breakdown",
    description: "Completion per connected platform.",
    icon: <LayoutGrid size={14} />,
    defaultVisible: false,
    emptyHint: "No platforms synced yet.",
    render: (ctx) => (ctx.byPlatform.length > 0 ? <PlatformBreakdownWidget {...ctx} /> : null),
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
  return { order, hidden };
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
