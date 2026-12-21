/**
 * API contract types — generated, not hand-written.
 *
 * Phase 1 step 2 (issue #104): every wire type is re-exported from
 * src/api/schema.d.ts, which `npm run api:generate` regenerates from the
 * committed openapi.json (the frontend CI job fails when the generated file
 * is stale). The hand-written duplicates that used to live here are deleted.
 * What remains below the re-exports are UI-local shapes that are not API
 * payloads (unions, render views, query params).
 */
import type { components } from "./api/schema";

type S = components["schemas"];

// --- wire types, re-exported from the generated schema ---
export type Account = S["Account"];
export type AchievementSearchResponse = S["AchievementSearchResponse"];
export type AchievementSearchResult = S["AchievementSearchResult"];
export type Activity = S["Activity"];
export type ActivityFeedItem = S["ActivityFeedItem"];
export type AuthLoginResponse = S["AuthLoginResponse"];
export type AuthSetupResponse = S["AuthSetupResponse"];
export type AuthStatus = S["AuthStatus"];
export type BackupInfo = S["BackupInfo"];
export type BackupsResponse = S["BackupsResponse"];
export type ChaseListItem = S["ChaseListItem"];
export type ConnectAccountResponse = S["ConnectAccountResponse"];
export type ConnectField = S["ConnectField"];
export type CreateBackupResponse = S["CreateBackupResponse"];
export type DeckProgress = S["DeckProgress"];
export type Diagnostics = S["Diagnostics"];
export type DiagnosticsLogLine = S["DiagnosticsLogLine"];
export type DiagnosticsLogs = S["DiagnosticsLogs"];
export type DismissGroupingResponse = S["DismissGroupingResponse"];
export type FamilyActivityResponse = S["FamilyActivityResponse"];
export type FamilyUnlockEvent = S["FamilyUnlockEvent"];
export type Game = S["Game"];
export type GameComparison = S["GameComparison"];
export type GameComparisonAchievement = S["GameComparisonAchievement"];
export type GameComparisonOwner = S["GameComparisonOwner"];
export type GameComparisonUnlock = S["GameComparisonUnlock"];
export type GameDeck = S["GameDeck"];
export type GameDetail = S["GameDetail"];
export type GamesResponse = S["GamesResponse"];
export type GogSetupResponse = S["GogSetupResponse"];
export type GogSetupSubmitResponse = S["GogSetupSubmitResponse"];
export type GroupingSuggestion = S["GroupingSuggestion"];
export type GroupingSuggestionsResponse = S["GroupingSuggestionsResponse"];
export type GroupResponse = S["GroupResponse"];
export type ImportExophaseCatalogResponse = S["ImportExophaseCatalogResponse"];
export type LeaderboardEntry = S["LeaderboardEntry"];
export type LeaderboardResponse = S["LeaderboardResponse"];
export type OnThisDayEntry = S["OnThisDayEntry"];
export type PlatformSchema = S["PlatformSchema"];
export type PlatformSummary = S["PlatformSummary"];
export type Profile = S["Profile"];
export type ProgressionPoint = S["ProgressionPoint"];
export type PsnConsolesResponse = S["PsnConsolesResponse"];
export type PsnServiceTicketResponse = S["PsnServiceTicketResponse"];
export type RecentUnlocksResponse = S["RecentUnlocksResponse"];
export type RefreshGuideLinksResponse = S["RefreshGuideLinksResponse"];
export type ServiceStatus = S["ServiceStatus"];
export type SessionUser = S["SessionUser"];
export type SgdbSearchResponse = S["SgdbSearchResponse"];
export type SgdbSearchResult = S["SgdbSearchResult"];
export type SharedGame = S["SharedGame"];
export type SharedGamePlayer = S["SharedGamePlayer"];
export type SharedGamesResponse = S["SharedGamesResponse"];
export type Stats = Omit<S["Stats"], "general"> & {
  // The statistics page reads `general` by string key (num("unlocked")), so
  // keep an index signature over the generated field set.
  general: S["GeneralStats"] & Record<string, number | string | null>;
};
export type StatusOk = S["StatusOk"];
export type Summary = S["Summary"];
export type SyncProgress = S["SyncProgress"];
export type SyncTriggerResponse = S["SyncTriggerResponse"];
export type UngroupResponse = S["UngroupResponse"];
export type UnlockEvent = S["UnlockEvent"];
export type User = S["User"];
export type UserListItem = S["UserListItem"];
export type XboxSetupPollResponse = S["XboxSetupPollResponse"];
export type XboxSetupResponse = S["XboxSetupResponse"];

// --- UI-local aliases over schema types ---

/** GET /api/games/{id}/achievements items (the schema calls them GameAchievement). */
export type Achievement = S["GameAchievement"];

/** One entry of GET /api/games: a lone game, or a deck of same-game entries. */
export type LibraryItem = Game | GameDeck;

/**
 * Shared render shape for the two milestone tracks: the mastered track's
 * entries carry no achievement_name, so it is optional here — both schema
 * tracks (AchievementMilestoneTrack / MasteredMilestoneTrack) are assignable.
 */
export type MilestoneEntry = Omit<S["AchievementMilestoneEntry"], "achievement_name"> & {
  achievement_name?: string | null;
};
export type MilestoneTrack = Omit<S["AchievementMilestoneTrack"], "reached" | "next"> & {
  reached: MilestoneEntry[];
  next: S["MilestoneNext"] | null;
};

/** Both tracks render through the same card, so they share the UI-local track shape. */
export type MilestonesResponse = { achievements: MilestoneTrack; mastered: MilestoneTrack };
