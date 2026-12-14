import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useSearchParams } from "react-router-dom";
import { useAppStore } from "./store/appStore";

/**
 * Routing tests for the app shell: tabs are real routes now, so navigation,
 * deep links and guards are App's job. The pages themselves are stubbed —
 * they have their own suites; here we only care which route renders.
 */

vi.mock("./api", () => ({
  api: new Proxy(
    {},
    {
      get: (_t, prop) => {
        if (prop === "summary") return vi.fn().mockResolvedValue(null);
        if (prop === "syncProgress") return vi.fn().mockResolvedValue({ running: false, platforms: {} });
        if (prop === "familyActivity") return vi.fn().mockResolvedValue({ events: [] });
        if (prop === "gameDetail")
          return vi.fn().mockResolvedValue({
            portrait_cover_url: null,
            sgdb_cover_url: "https://img.example/art.jpg",
            igdb_cover_url: null,
            icon_url: null,
          });
        return vi.fn().mockResolvedValue([]);
      },
    },
  ),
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
  );
}

const navLink = (name: string) => within(screen.getByRole("navigation")).getByRole("link", { name });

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

  /**
   * The mobile chrome is one shell, restyled below sm — not a second header and
   * a second nav. jsdom has no layout engine and evaluates no media query, so
   * these assert the breakpoint gates (the classes) and the wiring; what
   * actually paints at 390px is e2e/test_layout.py's job.
   */
  it("carries one nav and one sync control per layout, each gated to its side", () => {
    renderApp("/");

    // a mobile bar plus the desktop row would double every 'nav a' selector
    // and every aria-current
    expect(screen.getAllByRole("navigation")).toHaveLength(1);

    // both controls share the "Sync all" name on purpose: only one of them is
    // in the accessibility tree at a time, so a screen reader never sees two.
    const syncButtons = screen.getAllByRole("button", { name: "Sync all" });
    expect(syncButtons).toHaveLength(2);

    const icon = screen.getByTestId("sync-all-icon");
    expect(icon.className).toContain("sm:hidden"); // header icon: below sm only
    expect(icon.textContent).toBe(""); // icon only, no label

    const labelled = syncButtons.find((b) => b !== icon);
    expect(labelled?.textContent).toContain("Sync all");
    expect(labelled?.className).toContain("max-sm:hidden"); // row button: sm and up
  });

  it("drops the username from the logout control below sm", () => {
    renderApp("/");
    const logout = screen.getByTitle("Log out (tester)");
    const username = within(logout).getByText("tester");
    expect(username.className).toContain("hidden");
    expect(username.className).toContain("sm:inline");
    // with the span hidden the icon is all that is left on a phone, so the
    // control needs a name of its own (title alone is a tooltip, not a label)
    expect(logout.getAttribute("aria-label")).toBe("Log out (tester)");
  });

  it("wires the header sync icon to the same syncAll handler as the button", async () => {
    toastMock.info.mockClear();
    renderApp("/");

    fireEvent.click(screen.getByTestId("sync-all-icon"));

    await waitFor(() => expect(toastMock.info).toHaveBeenCalledWith("Sync started"));
  });

  it("disables the header sync icon while a sync is running", async () => {
    renderApp("/");
    // The on-mount poll seeds the store with a finished run and only re-arms
    // while one is running, so wait for that first tick: what this test sets
    // afterwards is then stable for the rest of the assertion.
    await waitFor(() => expect(useAppStore.getState().progress?.running).toBe(false));

    act(() => useAppStore.setState({ progress: { running: true, started_at: null, platforms: {} } }));

    expect(screen.getByTestId("sync-all-icon")).toBeDisabled();
    // same flag, same disabled state on the labelled desktop button — which by
    // then reads "Syncing…" (jsdom applies no media query, so both are here)
    expect(screen.getByRole("button", { name: "Syncing…" })).toBeDisabled();

    act(() => useAppStore.setState({ progress: null }));
  });
});
