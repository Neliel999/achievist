import type { ReactNode } from "react";
import type {
  ChaseListItem,
  FamilyUnlockEvent,
  Game,
  MilestonesResponse,
  PlatformChart,
  PlatformSummary,
  WidgetPrefs,
} from "../types";

/**
 * The shapes the widget registry is built from.
 *
 * A widget is data, not a component: `{ id, title, icon, defaultVisible,
 * render(ctx) }`. Home renders the registry filtered and ordered by the
 * user's saved layout, so adding a dashboard panel is a single entry here
 * rather than another block of hand-laid JSX in HomePage — which is how the
 * page ended up with a fixed pile of panels nobody could rearrange.
 *
 * Ids are a contract with the server: app/main.py's HOME_WIDGET_IDS is the
 * allowlist a saved layout is validated against, so an id added here must
 * exist there too, and vice versa.
 */

/** Ids the app knows how to render. Must match the server's allowlist. */
export type WidgetId =
  | "milestones"
  | "quick-wins"
  | "chase-list"
  | "last-played"
  | "recent-unlocks"
  | "platform-breakdown";

/**
 * Everything the widgets can draw from. HomePage fetches it all once and
 * hands it over, so a widget stays a pure function of data — no widget
 * fires its own request, which is what keeps the grid reorderable without
 * every panel re-running its fetch.
 */
export interface WidgetContext {
  milestones: MilestonesResponse | null;
  /** Games closest to 100%, fewest achievements remaining first. */
  quickWins: QuickWinItem[];
  chaseList: ChaseListItem[];
  /** Most recently played game, or null when nothing has a play date. */
  lastPlayed: Game | null;
  /** Recently played games, most recent first — the carousel behind last-played. */
  recentGames: Game[];
  /** Newest first, already filtered to the widget's day window. */
  recentUnlocks: FamilyUnlockEvent[];
  byPlatform: PlatformSummary[];
  navigate: (path: string) => void;
}

/** A per-widget setting control shown in customize mode. */
export type WidgetSettingSpec =
  | {
      key: "count" | "days";
      label: string;
      min: number;
      max: number;
      default: number;
      hint?: string;
      kind: "number";
    }
  | {
      key: "chart";
      label: string;
      options: { value: PlatformChart; label: string }[];
      default: PlatformChart;
      kind: "select";
    };

export interface QuickWinItem {
  platform_game_id: number;
  name: string;
  platform: string;
  icon_url: string | null;
  earned_achievements: number;
  total_achievements: number;
  completion_pct: number;
  remaining: number;
}

export interface WidgetDefinition {
  id: WidgetId;
  /** Shown in the card's title bar and in the picker. */
  title: string;
  /** One line under the title in the picker — what the panel is for. */
  description: string;
  icon: ReactNode;
  /**
   * Whether a brand-new dashboard (or one that has never mentioned this
   * widget) includes it. The three panels Home shipped with are `true` so
   * nobody's home page changes underneath them; the opt-in panels are
   * `false` and live in the picker.
   */
  defaultVisible: boolean;
  /**
   * The panel's body, or null when there's nothing to show.
   *
   * The emptiness check has to happen here rather than inside the body
   * component: Home decides whether to draw the card and its title bar
   * *before* mounting the body, so a component that returned null on its own
   * would leave an empty frame behind. In customize mode the frame is kept
   * anyway, and `emptyHint` fills it so the panel can still be moved or
   * removed.
   */
  render: (ctx: WidgetContext, prefs: WidgetPrefs) => ReactNode;
  /** Shown instead of the body when there is nothing to draw (customize mode). */
  emptyHint: string;
  /** Per-widget settings editable in customize mode (sizes live on the shell). */
  settings?: WidgetSettingSpec[];
  /**
   * Some panels bring their own card chrome (the milestone track cards are
   * already surfaces). Those render without the shell's frame.
   */
  framed?: boolean;
}
