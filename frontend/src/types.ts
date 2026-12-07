export interface PlatformSummary {
  platform: string;
  games: number;
  earned: number;
  possible: number;
  pct: number;
  total_playtime_minutes: number | null;
  last_sync: string | null;
  most_played: boolean;
}

export interface Profile {
  display_name: string | null;
  avatar_url: string | null;
  background_url: string | null;
  share_stats: boolean;
  /**
   * Home dashboard layout. Optional because the only other producers of a
   * Profile are tests and the SummaryBar fallback, neither of which cares
   * about it — and because the server has always sent it only since the
   * dashboard became customizable. Absent (undefined or null) means "never
   * customized": render the default.
   */
  home_layout?: HomeLayout | null;
}

/**
 * Which widgets sit on Home, in what order.
 *
 * `order` is every widget the user has — including hidden ones, so hiding
 * and re-showing puts a widget back where it was instead of at the bottom.
 * `hidden` names the subset that renders nothing. Ids are plain strings on
 * the wire; the ids the app knows live in widgets/registry.tsx and anything
 * else is dropped when the layout is read.
 */
export type PlatformChart = "list" | "pie" | "donut" | "bar";

/**
 * Widget-local settings, validated per widget id by the server
 * (app/main.py WIDGET_INT_SETTINGS / WIDGET_ENUM_SETTINGS — same contract).
 */
export interface WidgetSettings {
  /** last-played: how many recent games the carousel holds (1..20). */
  count?: number;
  /** last-played: seconds between carousel auto-advances (0..60, 0 = off). */
  autoplaySec?: number;
  /** recent-unlocks: look-back window in days (1..90, default 7). */
  days?: number;
  /** platform-breakdown: which chart to draw. */
  chart?: PlatformChart;
}

/** Per-widget prefs stored in the layout: grid position + spans + settings. */
export interface WidgetPrefs {
  /** Column on the dashboard grid (0..5); schema v2 — packed from `order` when absent. */
  x?: number;
  /** Row on the dashboard grid (0..63); schema v2 — packed from `order` when absent. */
  y?: number;
  /** Columns spanned on the 6-col dashboard grid (1..6). */
  w?: number;
  /** Rows spanned (1..8); the body scrolls when content is taller. */
  h?: number;
  settings?: WidgetSettings;
}

export interface HomeLayout {
  order: string[];
  hidden: string[];
  /** Layout schema version (LAYOUT_SCHEMA_VERSION); stamped on every save. */
  version?: number;
  /** Optional; absent means "all defaults" (layouts saved before prefs existed). */
  widgets?: Record<string, WidgetPrefs>;
}

export interface LeaderboardEntry {
  user_id: number;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  achievist_points: number;
  milestone_points: number;
  achievements_unlocked: number;
  games_played: number;
  games_completed: number;
}

export interface LeaderboardResponse {
  entries: LeaderboardEntry[];
  you_share: boolean;
}

export interface SharedGamePlayer {
  user_id: number;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  earned: number;
  total: number;
  completion_pct: number;
  last_played_at: string | null;
}

export interface SharedGame {
  platform_game_id: number;
  platform: string;
  name: string;
  icon_url: string | null;
  sgdb_cover_url: string | null;
  last_activity: string | null;
  players: SharedGamePlayer[];
}

export interface GameComparisonOwner {
  user_id: number;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
}

export interface GameComparisonUnlock {
  user_id: number;
  unlocked: boolean;
  unlocked_at: string | null;
}

export interface GameComparisonAchievement {
  id: number;
  platform_ach_id: string;
  name: string | null;
  description: string | null;
  icon_url: string | null;
  points: number | null;
  rarity_pct: number | null;
  guide_url: string | null;
  per_user: GameComparisonUnlock[];
}

export interface GameComparison {
  game: {
    id: number;
    platform: string;
    name: string;
    icon_url: string | null;
    sgdb_cover_url: string | null;
    guide_url: string | null;
  };
  owners: GameComparisonOwner[];
  achievements: GameComparisonAchievement[];
}

export interface SharedGamesResponse {
  games: SharedGame[];
  you_share: boolean;
}

export interface User {
  id: number;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  is_admin: boolean;
  created_at?: string;
}

export interface AuthStatus {
  logged_in: boolean;
  user: User | null;
  needs_setup: boolean;
}

export interface User {
  id: number;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  is_admin: boolean;
  created_at?: string;
}

export interface AuthStatus {
  logged_in: boolean;
  user: User | null;
  needs_setup: boolean;
}

export interface Summary {
  total_games: number;
  total_earned: number;
  total_possible: number;
  overall_pct: number;
  perfect_games: number;
  by_platform: PlatformSummary[];
}

export interface Game {
  platform_game_id: number;
  platform: string;
  platform_app_id: string;
  name: string;
  icon_url: string | null;
  store_id: string | null;
  psn_console: string | null;
  sgdb_cover_url: string | null;
  guide_url: string | null;
  igdb_cover_url: string | null;
  playtime_minutes: number | null;
  earned_achievements: number;
  total_achievements: number;
  completion_pct: number;
  last_played_at: string | null;
  // Estimated hours left to reach 100% (HLTB completionist time scaled by the
  // fraction still unearned). Null when the game has no completionist figure.
  hltb_remaining: number | null;
  // The canonical game this entry is grouped under, when the same game is
  // owned on several platforms (null = on its own).
  canonical_game_id: number | null;
  canonical_name: string | null;
  // Aggregate view of the whole group; null unless the group has 2+ entries.
  deck: GameDeck | null;
}

export interface GameDetail extends Game {
  hltb_main: number | null;
  hltb_extra: number | null;
  hltb_complete: number | null;
  rarity_summary: { tier: string; cnt: number }[];
  total_points: number;
  // Raw explicit portrait override (NULL = automatic default). igdb_cover_url
  // is the COALESCE of this with the IGDB cover; the detail-page backdrop
  // prefers the explicit portrait over the SGDB cover.
  portrait_cover_url: string | null;
}

export interface GameDeck {
  // Summed over every member entry.
  playtime_minutes: number;
  // The first member cover, used for members that have none of their own.
  cover_url: string | null;
  // Achievements matched across platforms by name; null when there are none.
  progress: { earned: number; total: number; pct: number } | null;
  members: Game[];
}

// A cluster of the user's entries that look like the same game, to group or dismiss.
export interface GroupingSuggestion {
  games: Pick<Game, "platform_game_id" | "platform" | "psn_console" | "name" | "completion_pct">[];
}

export interface GroupingSuggestionsResponse {
  suggestions: GroupingSuggestion[];
}

export interface SgdbSearchResult {
  id: number;
  name: string;
  heroes: string[];
  grids: string[];
  verticals: string[];
  icons: string[];
}

export interface SgdbSearchResponse {
  games?: SgdbSearchResult[];
  error?: string;
}

export interface Achievement {
  platform_ach_id: string;
  name: string | null;
  description: string | null;
  icon_url: string | null;
  points: number | null;
  rarity_pct: number | null;
  guide_url: string | null;
  unlocked: boolean | null;
  unlocked_at: string | null;
}

export interface AchievementSearchResult extends Achievement {
  platform_game_id: number;
  game_name: string;
  platform: string;
  sgdb_cover_url: string | null;
  game_icon_url: string | null;
}

export interface ChaseListItem {
  platform_game_id: number;
  platform_ach_id: string;
  name: string | null;
  icon_url: string | null;
  rarity_pct: number;
  game_name: string;
  platform: string;
}

export interface MilestoneEntry {
  threshold: number;
  /** Badge tier from app/milestones.py: bronze | silver | gold | platinum | diamond. */
  tier: string;
  /** What passing this milestone is worth on the leaderboard. */
  points: number;
  // Null when the crossing point couldn't be tied to a timestamped unlock —
  // the milestone still counts, it just can't name what got you there.
  reached_at: string | null;
  achievement_name: string | null;
  game_name: string | null;
  platform: string | null;
  icon_url: string | null;
}

export interface MilestoneTrack {
  /** Reached milestones, highest first. */
  reached: MilestoneEntry[];
  next: { threshold: number; current: number; remaining: number; tier: string; points: number } | null;
  /** Points from every milestone passed on this track. */
  points_earned: number;
}

export interface MilestonesResponse {
  achievements: MilestoneTrack;
  mastered: MilestoneTrack;
}

export interface AchievementSearchResponse {
  total: number;
  page: number;
  page_size: number;
  achievements: AchievementSearchResult[];
}

export interface GamesResponse {
  total: number;
  page: number;
  page_size: number;
  games: Game[];
}

export interface ConnectField {
  name: string;
  label: string;
  type: "text" | "password" | "select";
  required?: boolean;
  secret?: boolean;
  help?: string;
  options?: string[];
}

export interface PlatformSchema {
  key: string;
  label: string;
  auth_type: "form" | "oauth";
  fields: ConnectField[];
}

export interface Account {
  id: number;
  platform: string;
  external_id: string;
  display_name: string | null;
  enabled: boolean;
  status: string | null;
  last_error: string | null;
  last_synced_at: string | null;
  credentials: Record<string, string>;
}

export interface ActivityFeedItem {
  platform_game_id: number;
  name: string;
  platform: string;
  cover_url: string | null;
  day: string;
  count: number;
  icons: string[];
}

export interface Activity {
  heatmap: { day: string; count: number }[];
  current_streak: number;
  longest_streak: number;
  total_playtime_minutes: number;
  feed: ActivityFeedItem[];
}

export interface UnlockEvent {
  unlocked_at: string;
  game_name: string;
  platform: string;
  platform_game_id: number;
  achievement_name: string | null;
  icon_url: string | null;
  points: number | null;
}

export interface RecentUnlocksResponse {
  events: UnlockEvent[];
}

export interface FamilyUnlockEvent extends UnlockEvent {
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  is_you: boolean;
}

export interface FamilyActivityResponse {
  events: FamilyUnlockEvent[];
  you_share: boolean;
}

export interface BackupInfo {
  filename: string;
  size_bytes: number;
  created_at: string;
}

export interface BackupsResponse {
  backups: BackupInfo[];
  keep_count: number;
  interval_hours: number;
}

export interface SyncProgress {
  running: boolean;
  started_at: string | null;
  platforms: Record<
    string,
    { status: string; games_seen: number; achievements_synced: number; error: string | null }
  >;
}
