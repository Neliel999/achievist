import type {
  ChaseListItem,
  FamilyUnlockEvent,
  Game,
  MilestonesResponse,
  PlatformSummary,
} from "../../../types";
import type { WidgetDefinition } from "../dashboard/types";

export type { WidgetDefinition, WidgetSettingSpec } from "../dashboard/types";

/**
 * The Home dashboard's widget catalog is built from the generic dashboard
 * shapes (src/dashboard/): a widget is data, not a component. Home renders
 * its registry filtered and ordered by the user's saved layout, so adding a
 * panel is a single entry in registry.tsx rather than another block of
 * hand-laid JSX in the page.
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

/** A widget as Home's catalog declares it (context bound to Home's data). */
export type HomeWidgetDefinition = WidgetDefinition<WidgetId, WidgetContext>;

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
