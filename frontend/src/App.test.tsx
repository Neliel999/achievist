import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useSearchParams } from "react-router-dom";
import { useSettings } from "./store/settingsStore";
import type { SyncProgress } from "./types";

/**
 * Routing tests for the app shell: tabs are real routes now, so navigation,
 * deep links and guards are App's job. The pages themselves are stubbed —
 * they have their own suites; here we only care which route renders.
 */

// Mutable so one test can put the shell mid-sync: the polling loop reads this
// on every tick, and every other test sees an idle run with no accounts.
const syncProgressState = vi.hoisted(() => ({
  value: { running: false, started_at: null, accounts: {} } as SyncProgress,
}));

const apiMocks = vi.hoisted(() => ({
  summary: vi.fn(),
  accounts: vi.fn(),
  profile: vi.fn(),
  syncProgress: vi.fn(),
  syncAll: vi.fn(),
  familyActivity: vi.fn(),
  gameDetail: vi.fn(),
  games: vi.fn(),
  searchAchievements: vi.fn(),
}));

vi.mock("./api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: apiMocks,
  onProfileUpdated: vi.fn(() => () => {}),
  onUnauthorized: vi.fn(() => () => {}),
}));

const authState = vi.hoisted(() => ({ isAdmin: true }));
vi.mock("./lib/auth", () => ({
  useAuth: () => ({ user: { username: "tester", is_admin: authState.isAdmin }, logout: vi.fn() }),
}));

// Hoisted and stable: useSyncPolling depends on the toast object, so a fresh
// object per call would retrigger its effects in a render loop.
const toastMock = vi.hoisted(() => ({
  achievement: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}));
vi.mock("./lib/toast", () => ({
  useToast: () => toastMock,
}));

vi.mock("./features/home/HomePage", () => ({ HomePage: () => <div>HomePage-stub</div> }));
vi.mock("./features/games/GamesPage", () => ({ GamesPage: () => <div>GamesPage-stub</div> }));
vi.mock("./features/achievements/AchievementsPage", () => ({ AchievementsPage: () => <div>AchievementsPage-stub</div> }));
vi.mock("./features/activity/ActivityPage", () => ({ ActivityPage: () => <div>ActivityPage-stub</div> }));
vi.mock("./features/accounts/AccountsPage", () => ({ AccountsPage: () => <div>AccountsPage-stub</div> }));
vi.mock("./features/leaderboard/LeaderboardPage", () => ({ LeaderboardPage: () => <div>LeaderboardPage-stub</div> }));
vi.mock("./features/maintenance/MaintenancePage", () => ({ MaintenancePage: () => <div>MaintenancePage-stub</div> }));
vi.mock("./features/games/GameDetailPage", () => ({ GameDetailPage: () => <div>GameDetailPage-stub</div> }));
vi.mock("./features/leaderboard/GameComparePage", () => ({ GameComparePage: () => <div>GameComparePage-stub</div> }));
vi.mock("./features/statistics/StatisticsPage", () => ({ StatisticsPage: () => <div>StatisticsPage-stub</div> }));
vi.mock("./features/preferences/PreferencesPage", () => ({ PreferencesPage: () => <div>PreferencesPage-stub</div> }));

// jsdom never loads images; RouteBackdrop awaits decode(), so give it an
// Image whose decode resolves immediately.
class FakeImage {
  naturalWidth = 800;
  naturalHeight = 600;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  set src(_v: string) {
    queueMicrotask(() => this.onload?.());
  }
  decode() {
    return Promise.resolve();
  }
}
vi.stubGlobal("Image", FakeImage);

const { createQueryWrapper } = await import("./lib/queryClient");
const { useAppStore } = await import("./store/appStore");
const { default: App } = await import("./App");

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}

/** Rewrites the query string the way expanding a library deck does. */
function ParamProbe() {
  const [, setSearchParams] = useSearchParams();
  return (
    <button onClick={() => setSearchParams({ deck: "1" }, { replace: true })}>set-deck-param</button>
  );
}

function renderApp(initial: string, extra?: ReactNode) {
  return render(
    <MemoryRouter initialEntries={[initial]}>
      <App />
      <LocationProbe />
      {extra}
    </MemoryRouter>,
    { wrapper: createQueryWrapper() },
  );
}

const navLink = (name: string) => within(screen.getByRole("navigation")).getByRole("link", { name });

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  useAppStore.setState({ progress: null });
  syncProgressState.value = { running: false, started_at: null, accounts: {} };
  apiMocks.summary.mockResolvedValue(null);
  apiMocks.accounts.mockResolvedValue([]);
  apiMocks.profile.mockResolvedValue({
    display_name: "tester",
    avatar_url: null,
    background_url: null,
    share_stats: false,
  });
  apiMocks.syncProgress.mockImplementation(() => Promise.resolve(syncProgressState.value));
  apiMocks.syncAll.mockResolvedValue({ status: "started" });
  apiMocks.familyActivity.mockResolvedValue({ you_share: false, events: [] });
  apiMocks.gameDetail.mockResolvedValue({
    portrait_cover_url: null,
    sgdb_cover_url: "https://img.example/art.jpg",
    igdb_cover_url: null,
    icon_url: null,
  });
  apiMocks.games.mockResolvedValue({ games: [], total: 0, page: 1, page_size: 24 });
  apiMocks.searchAchievements.mockResolvedValue({ achievements: [] });
});

afterEach(() => vi.restoreAllMocks());

describe("App routing", () => {
  it("navigates to a real route when a nav tab is clicked", async () => {
    renderApp("/");
    expect(screen.getByText("HomePage-stub")).toBeTruthy();
    fireEvent.click(navLink("Games"));
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/games"));
    expect(await screen.findByText("GamesPage-stub")).toBeTruthy();
  });

  it("keeps the parent tab active on routed detail pages", () => {
    renderApp("/games/42");
    expect(screen.getByText("GameDetailPage-stub")).toBeTruthy();
    expect(navLink("Games").getAttribute("aria-current")).toBe("page");
  });

  it("redirects legacy ?tab= deep links to the real route, preserving extra params", async () => {
    renderApp("/?tab=achievements&unlocked=false&sort=rarity");
    await waitFor(() =>
      expect(screen.getByTestId("location").textContent).toBe("/achievements?unlocked=false&sort=rarity"),
    );
    expect(await screen.findByText("AchievementsPage-stub")).toBeTruthy();
  });

  it("redirects non-admins away from /maintenance", async () => {
    authState.isAdmin = false;
    renderApp("/maintenance");
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/"));
    expect(await screen.findByText("HomePage-stub")).toBeTruthy();
    authState.isAdmin = true;
  });

  it("ignores ?tab=maintenance for non-admins (stays on /)", async () => {
    authState.isAdmin = false;
    renderApp("/?tab=maintenance");
    // no redirect to /maintenance; the tab param is simply ignored
    expect(screen.getByTestId("location").textContent).toBe("/?tab=maintenance");
    expect(screen.queryByText("MaintenancePage-stub")).toBeNull();
    authState.isAdmin = true;
  });

  it("routes /preferences to the preferences page", async () => {
    renderApp("/");
    fireEvent.click(navLink("Preferences"));
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/preferences"));
    expect(await screen.findByText("PreferencesPage-stub")).toBeTruthy();
  });

  it("redirects unknown paths home", async () => {
    renderApp("/no-such-page");
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/"));
  });

  it("shows the shell-level art backdrop and header scrim on game routes only", async () => {
    renderApp("/games/42");
    expect(await screen.findByTestId("route-backdrop")).toBeTruthy();
    expect(screen.getByTestId("route-scrim")).toBeTruthy();
    fireEvent.click(navLink("Home"));
    await waitFor(() => expect(screen.queryByTestId("route-scrim")).toBeNull());
    await waitFor(() => expect(screen.queryByTestId("route-backdrop")).toBeNull(), { timeout: 3000 });
  });

  it("renders no backdrop on non-game routes", () => {
    renderApp("/");
    expect(screen.queryByTestId("route-backdrop")).toBeNull();
    expect(screen.queryByTestId("route-scrim")).toBeNull();
  });

  it("scrolls to top on a route change but not on a query-string-only change", async () => {
    const scrollTo = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    renderApp("/", <ParamProbe />);

    // A real route change (push) still resets the viewport.
    fireEvent.click(navLink("Games"));
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/games"));
    expect(scrollTo).toHaveBeenCalledWith(0, 0);

    // Expanding a library deck only rewrites the query string with `replace`,
    // which flips navType PUSH -> REPLACE while the pathname stays put — that
    // must not scroll (it used to, so the deck opened off-screen on a phone).
    scrollTo.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "set-deck-param" }));
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/games?deck=1"));
    expect(scrollTo).not.toHaveBeenCalled();
  });
});

describe("motion preference attribute on <html>", () => {
  afterEach(() => {
    act(() => useSettings.getState().set({ motion: "full" }));
    document.documentElement.removeAttribute("data-motion");
  });

  it.each(["reduced", "off"] as const)('sets data-motion="%s" on <html> for that preference', (pref) => {
    act(() => useSettings.getState().set({ motion: pref }));
    renderApp("/");
    expect(document.documentElement.getAttribute("data-motion")).toBe(pref);
  });

  it('removes data-motion from <html> when the preference is "full"', () => {
    act(() => useSettings.getState().set({ motion: "reduced" }));
    renderApp("/");
    expect(document.documentElement.getAttribute("data-motion")).toBe("reduced");
    act(() => useSettings.getState().set({ motion: "full" }));
    expect(document.documentElement.getAttribute("data-motion")).toBeNull();
  });

  it('sets data-motion="reduced" on <html> when only the OS requests reduced motion', () => {
    vi.spyOn(window, "matchMedia").mockImplementation((query: string) =>
      ({
        matches: query.includes("prefers-reduced-motion"),
        media: query,
        onchange: null,
        addListener() {},
        removeListener() {},
        addEventListener() {},
        removeEventListener() {},
        dispatchEvent: () => false,
      }) as unknown as MediaQueryList,
    );
    renderApp("/");
    expect(document.documentElement.getAttribute("data-motion")).toBe("reduced");
  });
});

describe("App sync progress", () => {
  const syncingAccount = (accountId: number, gamesSeen: number, displayName: string | null) => ({
    account_id: accountId,
    platform: "steam",
    display_name: displayName,
    user_id: 1,
    status: "running",
    games_seen: gamesSeen,
    achievements_synced: 0,
    error: null,
  });

  it("shows one chip per account, disambiguated by display name", async () => {
    // Progress entries are keyed per account now: two Steam logins in one
    // household keep two chips instead of overwriting each other, and the
    // display name tells them apart.
    syncProgressState.value = {
      running: true,
      started_at: "2026-01-02T03:04:05+00:00",
      accounts: { "11": syncingAccount(11, 3, "dad"), "12": syncingAccount(12, 1, "kid") },
    };
    try {
      renderApp("/");
      expect(await screen.findByText("steam (dad): running · 3 games")).toBeTruthy();
      expect(screen.getByText("steam (kid): running · 1 games")).toBeTruthy();
    } finally {
      syncProgressState.value = { running: false, started_at: null, accounts: {} };
    }
  });

  it("falls back to the bare platform label for an account with no display name", async () => {
    syncProgressState.value = {
      running: true,
      started_at: "2026-01-02T03:04:05+00:00",
      accounts: { "21": syncingAccount(21, 2, null) },
    };
    try {
      renderApp("/");
      expect(await screen.findByText("steam: running · 2 games")).toBeTruthy();
    } finally {
      syncProgressState.value = { running: false, started_at: null, accounts: {} };
    }
  });

  it("engages the progress poller when the sync button starts a run (#144)", async () => {
    try {
      renderApp("/");
      // Let the initial idle progress fetch settle so the next one is the
      // button-triggered refetch.
      await waitFor(() =>
        expect(useAppStore.getState().progress).toEqual({ running: false, started_at: null, accounts: {} }),
      );
      const before = apiMocks.syncProgress.mock.calls.length;

      syncProgressState.value = {
        running: true,
        started_at: "2026-01-02T03:04:05+00:00",
        accounts: { "21": syncingAccount(21, 2, null) },
      };
      fireEvent.click(screen.getByRole("button", { name: /sync all/i }));

      expect(await screen.findByText("steam: running · 2 games")).toBeTruthy();
      expect(apiMocks.syncAll).toHaveBeenCalledTimes(1);
      expect(apiMocks.syncProgress.mock.calls.length).toBeGreaterThan(before);
      expect(screen.getByRole("button", { name: /syncing/i }).hasAttribute("disabled")).toBe(true);
    } finally {
      syncProgressState.value = { running: false, started_at: null, accounts: {} };
    }
  });

  it("reports the outcome and refreshes server data when a run finishes", async () => {
    syncProgressState.value = {
      running: true,
      started_at: "2026-01-02T03:04:05+00:00",
      accounts: { "11": syncingAccount(11, 3, "dad") },
    };
    try {
      renderApp("/");
      expect(await screen.findByText("steam (dad): running · 3 games")).toBeTruthy();
      const summaryCalls = apiMocks.summary.mock.calls.length;
      const accountsCalls = apiMocks.accounts.mock.calls.length;
      const activityCalls = apiMocks.familyActivity.mock.calls.length;

      syncProgressState.value = {
        running: false,
        started_at: "2026-01-02T03:04:05+00:00",
        accounts: {
          "11": { ...syncingAccount(11, 3, "dad"), status: "error", error: "boom" },
        },
      };

      await waitFor(
        () => expect(toastMock.error).toHaveBeenCalledWith("Sync finished with 1 error: steam"),
        { timeout: 3500 },
      );
      expect(apiMocks.summary.mock.calls.length).toBeGreaterThan(summaryCalls);
      expect(apiMocks.accounts.mock.calls.length).toBeGreaterThan(accountsCalls);
      expect(apiMocks.familyActivity.mock.calls.length).toBeGreaterThan(activityCalls);
    } finally {
      syncProgressState.value = { running: false, started_at: null, accounts: {} };
    }
  });
});

describe("App shell queries", () => {
  it("keeps rendering the shell when summary and account-error queries fail", async () => {
    apiMocks.summary.mockRejectedValue(new Error("summary down"));
    apiMocks.accounts.mockRejectedValue(new Error("accounts down"));
    renderApp("/");
    expect(await screen.findByText("HomePage-stub")).toBeTruthy();
    // summary/account-error failures degrade silently as before — no invented
    // error UI in the shell.
    expect(screen.queryByText("summary down")).toBeNull();
    expect(screen.queryByText("accounts down")).toBeNull();
  });
});
