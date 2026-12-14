import { Flame, Gamepad2, LayoutGrid, Medal, Target, Zap } from "lucide-react";
import { ChaseListWidget } from "./ChaseListWidget";
import { LastPlayedWidget } from "./LastPlayedWidget";
import { MilestonesWidget } from "./MilestonesWidget";
import { PlatformBreakdownWidget } from "./PlatformBreakdownWidget";
import { QuickWinsWidget } from "./QuickWinsWidget";
import { RecentUnlocksWidget } from "./RecentUnlocksWidget";
import type { HomeWidgetDefinition, WidgetId } from "./types";
import type { HomeLayout, PlatformChart, WidgetSettings } from "../../../types";
import { DEFAULT_W } from "../dashboard/layout";

export type { QuickWinItem, WidgetContext, WidgetId } from "./types";
export type { HomeWidgetDefinition } from "./types";

/**
 * The Home dashboard's widget catalog.
 *
 * Ordered as a "most useful first" list — the picker follows this order, and
 * so does the fallback when a layout is missing or unreadable. The generic
 * dashboard machinery lives in src/dashboard/; this file only declares what
 * Home's panels are.
 *
 * The ids are the contract: app/main.py's HOME_WIDGET_IDS validates saved
 * layouts against the same set, so adding a panel means adding it to both.
 */
export const WIDGETS: HomeWidgetDefinition[] = [
  {
    id: "milestones",
    title: "Milestones",
    description: "The latest achievement and mastered-game landmarks, plus what's next.",
    icon: <Medal size={14} />,
    tone: "amber",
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
    tone: "accent",
    defaultVisible: true,
    emptyHint: "Nothing in progress yet — start a game and its nearest completions show up here.",
    render: (ctx) => (ctx.quickWins.length > 0 ? <QuickWinsWidget {...ctx} /> : null),
  },
  {
    id: "chase-list",
    title: "Chase list",
    description: "Rarest locked achievements in the games you're playing right now.",
    icon: <Target size={14} />,
    tone: "rose",
    defaultVisible: true,
    emptyHint: "Nothing to chase in your current games.",
    render: (ctx) => (ctx.chaseList.length > 0 ? <ChaseListWidget {...ctx} /> : null),
  },
  {
    id: "last-played",
    title: "Last played",
    description: "The game you had open last, with its completion so far.",
    icon: <Gamepad2 size={14} />,
    tone: "violet",
    defaultVisible: false,
    emptyHint: "No play dates recorded yet.",
    settings: [
      { key: "count", kind: "number", label: "Games in the carousel", min: 1, max: 20, default: 5,
        hint: "How many of your last played games the widget cycles through" },
      { key: "autoplaySec", kind: "number", label: "Auto-advance (sec)", min: 0, max: 60, default: 5,
        hint: "Seconds between automatic slides; 0 turns auto-advance off" },
    ],
    render: (ctx, prefs) =>
      ctx.recentGames.length > 0 ? (
        <LastPlayedWidget
          {...ctx}
          count={prefs.settings?.count ?? 5}
          autoplaySec={prefs.settings?.autoplaySec ?? 5}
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
    tone: "green",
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
    tone: "cyan",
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

export function widgetById(id: string): HomeWidgetDefinition | undefined {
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

/** One setting with its spec default as fallback. */
export function widgetSetting<K extends keyof WidgetSettings>(
  layout: HomeLayout,
  id: WidgetId,
  key: K,
): WidgetSettings[K] | undefined {
  const spec = WIDGETS.find((w) => w.id === id)?.settings?.find((s) => s.key === key);
  const v = layout.widgets?.[id]?.settings?.[key];
  if (v !== undefined) return v;
  return spec?.default as WidgetSettings[K] | undefined;
}

// The generic layout machinery (normalize/pack/reorder/applyGrid) lives in
// src/dashboard/layout.ts — import it from there, not from this catalog.
