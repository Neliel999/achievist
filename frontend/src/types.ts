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
  // Discriminator of the LibraryItem union (issue #176): a Game never
  // references its deck; a deck references its member games.
  type: "game";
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
}

export interface GameDetail extends Omit<Game, "type"> {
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

export interface DeckProgress {
  // Achievements matched across platforms by name; null when there are none.
  earned: number;
  total: number;
  pct: number;
}

// A grouped library item: the deck aggregate plus its member games.
export interface GameDeck {
  type: "deck";
  canonical_game_id: number;
  // Canonical name when grouped, else the representative entry's name.
  name: string;
  icon_url: string | null;
  sgdb_cover_url: string | null;
  // The first member cover, used for members that have none of their own.
  cover_url: string | null;
  // Summed over every member entry.
  playtime_minutes: number;
  completion_pct: number;
  progress: DeckProgress | null;
  members: Game[];
}

// One entry of GET /api/games: a lone game, or a deck of same-game entries.
export type LibraryItem = Game | GameDeck;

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
  games: LibraryItem[];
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
  // Keyed per linked account, not per platform: several accounts can share a
  // platform (a household with two Steam logins), and each keeps its own entry.
  accounts: Record<
    string,
    {
      account_id: number | null;
      platform: string;
      display_name: string | null;
      user_id: number | null;
      status: string;
      games_seen: number;
      achievements_synced: number;
      error: string | null;
    }
  >;
}

export interface ProgressionPoint {
  month: string;
  cnt: number;
  total: number;
}

export interface OnThisDayEntry {
  years_ago: number;
  unlocked_at: string;
  achievement_name: string;
  icon_url: string | null;
  game_name: string;
  platform: string;
}

export interface Stats {
  general: Record<string, number | string | null>;
  rarity: { tier: string; cnt: number }[];
  completion_dist: { bracket: string; cnt: number }[];
  platforms: { platform: string; earned: number }[];
  progression: ProgressionPoint[];
  points_progression: ProgressionPoint[];
  progression_years: number[];
  on_this_day: OnThisDayEntry[];
}

// Server-side diagnostics (admin only) — see app/routers/diagnostics.py.
// `version` is the build reporting itself; "dev" in a checkout.
export interface Diagnostics {
  version: string;
  python: string;
  platform: string;
  log_buffer_size: number;
  log_buffer_capacity: number;
}

export interface DiagnosticsLogLine {
  time: string;
  level: string;
  logger: string;
  message: string;
}

export interface DiagnosticsLogs {
  lines: DiagnosticsLogLine[];
  count: number;
  buffer_size: number;
  buffer_capacity: number;
}

// GET /api/xbox-setup: what the user has to type at microsoft.com/devicelogin.
export interface XboxSetupResponse {
  user_code: string;
  verification_uri: string;
  device_code: string;
  expires_in_seconds?: number | null;
  interval?: number;
  instructions?: string;
}

export interface XboxSetupPollResponse {
  // "pending" while the user is still signing in, "done" once the refresh
  // token is stored. Deliberately a plain string, not a union: the poll loop
  // must treat any other value as terminal instead of polling forever.
  status: string;
  xuid?: string;
  message?: string;
  env_hint?: string;
}

// POST /api/games/{id}/import-exophase-catalog. Failures (no owner, no
// Exophase match) come back as non-2xx and throw — there is no `error`
// field on the success body.
export interface ImportExophaseCatalogResponse {
  game_name?: string;
  exo_slug?: string;
  awards_found?: number;
  achievements_created?: number;
}
