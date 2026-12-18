import type {
  Account,
  Achievement,
  AchievementSearchResponse,
  ChaseListItem,
  MilestonesResponse,
  Activity,
  AuthStatus,
  BackupsResponse,
  Diagnostics,
  DiagnosticsLogs,
  FamilyActivityResponse,
  GameComparison,
  GameDetail,
  GamesResponse,
  GroupingSuggestionsResponse,
  LeaderboardResponse,
  PlatformSchema,
  Profile,
  SharedGamesResponse,
  RecentUnlocksResponse,
  SgdbSearchResponse,
  Stats,
  Summary,
  SyncProgress,
  User,
} from "./types";

// Session cookie expiring mid-use (or never having been set) surfaces as a
// 401 from any endpoint. Rather than have every page handle that specially,
// AuthGate registers a handler here once that bounces back to the login
// screen — /api/auth/* calls themselves are exempt, since a wrong password
// legitimately 401s and shouldn't trigger a "session expired" bounce.
let unauthorizedHandler: (() => void) | null = null;
export function onUnauthorized(handler: () => void) {
  unauthorizedHandler = handler;
}
function reportIfUnauthorized(url: string, status: number) {
  if (status === 401 && !url.startsWith("/api/auth/")) unauthorizedHandler?.();
}

// AppBackground fetches the profile once on mount, same as SummaryBar — but
// it has no props/callback wired to ProfileEditModal's save, so without this
// it'd stay stale until the next full page load. Broadcasting here instead
// of threading a callback through App/SummaryBar/ProfileEditModal keeps the
// background layer decoupled from where profile edits happen to live.
const profileUpdatedHandlers = new Set<(p: Profile) => void>();
export function onProfileUpdated(handler: (p: Profile) => void): () => void {
  profileUpdatedHandlers.add(handler);
  return () => {
    profileUpdatedHandlers.delete(handler);
  };
}
function notifyProfileUpdated(p: Profile) {
  profileUpdatedHandlers.forEach((h) => h(p));
}

// The API explains failures in a `detail` string ("Device code expired. Start
// the flow again."). Surface that instead of the JSON envelope or a bare
// status, and fall back to the status only when the body says nothing useful.
async function errorMessage(r: Response): Promise<string> {
  const raw = await r.text();
  try {
    const detail = JSON.parse(raw).detail;
    // FastAPI sends a list of objects for 422s; the raw body reads better.
    if (typeof detail === "string" && detail) return detail;
  } catch {
    /* not JSON: the body is already the message */
  }
  return raw || `${r.status}`;
}

// Non-2xx responses throw this. `status` lets callers tell error classes
// apart (e.g. only a 404 no-match prompts for a retry) while `message` is the
// server's `detail` string.
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) {
    reportIfUnauthorized(url, r.status);
    throw new ApiError(r.status, await errorMessage(r));
  }
  return r.json() as Promise<T>;
}

async function send<T>(url: string, method: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    reportIfUnauthorized(url, r.status);
    throw new ApiError(r.status, await errorMessage(r));
  }
  if (r.status === 204) return undefined as T;
  return r.json().catch(() => undefined) as Promise<T>;
}

// ?ids=1&ids=2 — repeated params, as the grouping endpoints expect.
function idsQuery(ids: number[]): string {
  return ids.map((id) => `ids=${id}`).join("&");
}

export interface GamesQuery {
  sort?: string;
  platform?: string;
  console?: string;
  search?: string;
  completion?: string;
  page?: number;
  page_size?: number;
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

export interface AchievementSearchQuery {
  q?: string;
  rarity?: string;
  platform?: string;
  unlocked?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}

// POST /api/games/{id}/import-exophase-catalog. Failures (no owner, no
// Exophase match) come back as non-2xx and throw here — there is no
// `error` field on the success body.
export interface ImportExophaseCatalogResponse {
  game_name?: string;
  exo_slug?: string;
  awards_found?: number;
  achievements_created?: number;
}

export const api = {
  authStatus: () => get<AuthStatus>("/api/auth/status"),
  authSetup: (username: string, password: string) =>
    send<User>("/api/auth/setup", "POST", { username, password }),
  login: (username: string, password: string) =>
    send<User>("/api/auth/login", "POST", { username, password }),
  logout: () => send<{ status: string }>("/api/auth/logout", "POST"),

  users: () => get<User[]>("/api/users"),
  createUser: (body: { username: string; password: string; display_name?: string; is_admin?: boolean }) =>
    send<User>("/api/users", "POST", body),
  deleteUser: (id: number) => send<void>(`/api/users/${id}`, "DELETE"),

  summary: () => get<Summary>("/api/summary"),
  statistics: () => get<Stats>("/api/statistics"),

  profile: () => get<Profile>("/api/profile"),
  updateProfile: (p: Profile) =>
    send<Profile>("/api/profile", "PUT", p).then((saved) => {
      notifyProfileUpdated(saved);
      return saved;
    }),

  leaderboard: (params?: { platform?: string; window?: string }) => {
    const q = new URLSearchParams();
    if (params?.platform) q.set("platform", params.platform);
    if (params?.window) q.set("window", params.window);
    const qs = q.toString();
    return get<LeaderboardResponse>(`/api/leaderboard${qs ? `?${qs}` : ""}`);
  },
  sharedGames: (params?: { platform?: string }) => {
    const q = new URLSearchParams();
    if (params?.platform) q.set("platform", params.platform);
    const qs = q.toString();
    return get<SharedGamesResponse>(`/api/leaderboard/games${qs ? `?${qs}` : ""}`);
  },
  compareGame: (platformGameId: number) =>
    get<GameComparison>(`/api/leaderboard/games/${platformGameId}/compare`),

  games: (q: GamesQuery) => {
    const params = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
    });
    return get<GamesResponse>(`/api/games?${params.toString()}`);
  },

  psnConsoles: () => get<{ consoles: string[] }>("/api/psn/consoles"),
  // Group platform entries of the same game into one deck (and back apart).
  groupGames: (ids: number[]) => send<{ canonical_game_id: number }>(`/api/games/group?${idsQuery(ids)}`, "POST"),
  ungroupGames: (ids: number[]) => send<{ ungrouped: number }>(`/api/games/ungroup?${idsQuery(ids)}`, "POST"),
  groupingSuggestions: () => get<GroupingSuggestionsResponse>("/api/games/grouping-suggestions"),
  dismissGroupingSuggestion: (ids: number[]) =>
    send<{ dismissed: number }>(`/api/games/grouping-suggestions/dismiss?${idsQuery(ids)}`, "POST"),

  gameDetail: (id: number) => get<GameDetail>(`/api/games/${id}`),
  gameAchievements: (id: number) => get<Achievement[]>(`/api/games/${id}/achievements`),
  refreshGuideLinks: (id: number) => send<{ guide_url: string | null }>(`/api/games/${id}/refresh-guide-links`, "POST"),
  importExophaseCatalog: (id: number, altTitle?: string) =>
    send<ImportExophaseCatalogResponse>(
      `/api/games/${id}/import-exophase-catalog`, "POST", altTitle ? { alt_title: altTitle } : undefined,
    ),

  platforms: () => get<PlatformSchema[]>("/api/platforms"),
  accounts: () => get<Account[]>("/api/accounts"),
  connectAccount: (body: { platform: string; external_id?: string; credentials: Record<string, string> }) =>
    send<{ id: number; status: string }>("/api/accounts", "POST", body),
  disconnectAccount: (id: number) => send<void>(`/api/accounts/${id}`, "DELETE"),
  syncAccount: (id: number) => send<{ status: string }>(`/api/accounts/${id}/sync`, "POST"),

  activity: () => get<Activity>("/api/activity"),

  syncAll: () => send<{ status: string }>("/api/sync", "POST"),
  syncProgress: () => get<SyncProgress>("/api/sync/progress"),

  // Xbox backend sign-in (used to look up public profiles by gamertag)
  xboxServiceStatus: () => get<{ signed_in: boolean }>("/api/xbox-service-status"),
  // Admin-only device-code sign-in: it re-points the install-wide refresh
  // token. device_code carries '+'/'='/'/' characters, so it must be encoded.
  xboxSetup: () => get<XboxSetupResponse>("/api/xbox-setup"),
  xboxSetupPoll: (deviceCode: string) =>
    get<XboxSetupPollResponse>(`/api/xbox-setup-poll?device_code=${encodeURIComponent(deviceCode)}`),

  // PlayStation backend service credential (used to look up public trophies by Online ID)
  psnServiceStatus: () => get<{ signed_in: boolean }>("/api/psn-service-status"),
  psnServiceTicket: (npsso: string) =>
    send<{ status: string }>("/api/psn-service-ticket", "POST", { npsso }),

  // GOG sign-in: paste-the-code flow (GOG's public Galaxy client has a fixed
  // redirect_uri, so the user copies ?code=... from GOG's on_login_success page)
  gogSetup: () => get<{ authorize_url: string }>("/api/gog-setup"),
  gogSubmitCode: (code: string) =>
    send<{ status: string; id: number; external_id: string; username?: string | null }>(
      "/api/gog-setup",
      "POST",
      { code },
    ),

  // Backups
  backups: () => get<BackupsResponse>("/api/backups"),
  createBackup: () => send<{ filename: string }>("/api/backups", "POST"),
  deleteBackup: (filename: string) =>
    send<void>(`/api/backups/${encodeURIComponent(filename)}`, "DELETE"),

  // Diagnostics (admin): the server's own view of its recent log. Secret
  // values are scrubbed server-side before they get here.
  diagnostics: () => get<Diagnostics>("/api/diagnostics"),
  diagnosticsLogs: (limit?: number, level?: string) => {
    const q = new URLSearchParams();
    if (limit !== undefined) q.set("limit", String(limit));
    if (level) q.set("level", level);
    const qs = q.toString();
    return get<DiagnosticsLogs>(`/api/diagnostics/logs${qs ? `?${qs}` : ""}`);
  },

  // SGDB art search (per-game art overrides below)
  sgdbSearch: (q: string) => get<SgdbSearchResponse>(`/api/sgdb-search?q=${encodeURIComponent(q)}`),
  // Per-game art overrides (cover | portrait | icon); empty url resets
  artSet: (platformGameId: number, field: "cover" | "portrait" | "icon", url: string) =>
    send<{ status: string }>(
      `/api/art-set?platform_game_id=${platformGameId}&field=${field}&url=${encodeURIComponent(url)}`,
      "POST",
    ),
  sgdbRefresh: (force: boolean) =>
    send<{ status: string }>(`/api/sgdb-refresh?force=${force}`, "POST"),
  hltbRefresh: () => send<{ status: string }>("/api/hltb-refresh", "POST"),

  // Achievement-unlock notification feed
  recentUnlocks: (since: string) =>
    get<RecentUnlocksResponse>(`/api/unlocks/recent?since=${encodeURIComponent(since)}`),
  familyActivity: (since: string) =>
    get<FamilyActivityResponse>(`/api/activity/family?since=${encodeURIComponent(since)}`),

  milestones: () => get<MilestonesResponse>("/api/milestones"),
  chaseList: () => get<ChaseListItem[]>("/api/chase-list"),

  searchAchievements: (q: AchievementSearchQuery) => {
    const params = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
    });
    return get<AchievementSearchResponse>(`/api/achievements/search?${params.toString()}`);
  },
};
