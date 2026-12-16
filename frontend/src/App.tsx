import { useEffect, useRef, lazy, Suspense } from "react";
import { matchPath, Navigate, Route, Routes, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { LogOut, RefreshCw, Trophy } from "lucide-react";
import { useAuth } from "./lib/auth";
import { useToast } from "./lib/toast";
import { PAGE_ENTER, usePageTransition } from "./lib/motion";
import { useSettings, applyAccent } from "./store/settingsStore";
import { useAppStore } from "./store/appStore";
import { useSyncPolling } from "./hooks/useSyncPolling";
import { AppBackground } from "./components/AppBackground";
import { RouteBackdrop } from "./components/RouteBackdrop";
import { Nav, visibleTabs, type Tab } from "./components/Nav";
import { SummaryBar } from "./components/SummaryBar";
import { BackToTop } from "./components/BackToTop";
import { CommandPalette } from "./components/CommandPalette";
import { Button } from "./components/ui";
import { HomePage } from "./features/home/HomePage.tsx";
import { GamesPage } from "./features/games/GamesPage.tsx";
import { AchievementsPage } from "./features/achievements/AchievementsPage.tsx";
import { ActivityPage } from "./features/activity/ActivityPage.tsx";
import { AccountsPage } from "./features/accounts/AccountsPage.tsx";
import { LeaderboardPage } from "./features/leaderboard/LeaderboardPage.tsx";
import { MaintenancePage } from "./features/maintenance/MaintenancePage.tsx";
import { GameDetailPage } from "./features/games/GameDetailPage.tsx";
import { GameComparePage } from "./features/leaderboard/GameComparePage.tsx";
import { PreferencesPage } from "./features/preferences/PreferencesPage";

// Statistics pulls in recharts (~340 kB); load it only when the tab is opened.
const StatisticsPage = lazy(() =>
  import("./features/statistics/StatisticsPage.tsx").then((m) => ({ default: m.StatisticsPage })),
);

/** The nav pill for a path: /games/123 still highlights Games, /leaderboard/games/1 Leaderboard. */
function tabFromPath(pathname: string, isAdmin: boolean): Tab {
  const seg = pathname.split("/")[1] as Tab | "";
  return seg && visibleTabs(isAdmin).includes(seg as Tab) ? (seg as Tab) : "home";
}

export default function App() {
  const toast = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout } = useAuth();
  const [searchParams] = useSearchParams();
  const pageTrans = usePageTransition();
  const ambient = useSettings((s) => s.ambient);
  const accent = useSettings((s) => s.accent);
  const motionPref = useSettings((s) => s.motion);
  const navType = useNavigationType();
  const mainRef = useRef<HTMLElement>(null);

  // After a client-side navigation: move focus into the new page (keyboard and
  // screen-reader users would otherwise stay on the nav control they clicked)
  // and scroll to top — except on back/forward, where the scroll position is
  // the point. The initial mount is skipped: on first load focus must stay on
  // <body> so the first Tab reaches the skip link.
  //
  // Only a pathname change counts as navigation. Filter tweaks and expanding a
  // library deck are `replace` navigations that keep the pathname, but they
  // still flip navType (PUSH -> REPLACE on the first one), which used to re-fire
  // this effect and yank the page to the top — the deck opened off-screen and
  // the next tap closed it again. prevPathname gates both the focus move and
  // the scroll so query-string-only changes leave the viewport alone.
  const prevPathname = useRef(location.pathname);
  const isFirstNav = useRef(true);
  useEffect(() => {
    const pathChanged = prevPathname.current !== location.pathname;
    prevPathname.current = location.pathname;
    if (isFirstNav.current) {
      isFirstNav.current = false;
    } else if (pathChanged) {
      mainRef.current?.focus({ preventScroll: true });
    }
    if (pathChanged && navType !== "POP") window.scrollTo(0, 0);
  }, [location.pathname, navType]);

  // Accent presets are plain CSS vars (TW4 utilities reference them).
  useEffect(() => {
    applyAccent(accent);
  }, [accent]);
  const tab = tabFromPath(location.pathname, user.is_admin);

  // App-global state and the polling loops live in the store/hooks now.
  const summary = useAppStore((s) => s.summary);
  const progress = useAppStore((s) => s.progress);
  const accountErrors = useAppStore((s) => s.accountErrors);
  const loadAccountErrors = useAppStore((s) => s.loadAccountErrors);
  const syncAllStart = useAppStore((s) => s.syncAll);
  useSyncPolling();

  // Legacy deep links (/?tab=games, /?tab=achievements&unlocked=false…, also
  // used by the e2e suite) land with a tab param: redirect to the real route,
  // preserving the remaining params — AchievementsPage reads its own filters
  // from the query string, so they survive the hop.
  useEffect(() => {
    const t = searchParams.get("tab") as Tab | null;
    // Checked against the tabs this user can actually see, so a hand-typed
    // ?tab=maintenance doesn't land a non-admin on a tab that isn't theirs.
    if (!t || !visibleTabs(user.is_admin).includes(t)) return;
    const target = t === "home" ? "/" : `/${t}`;
    if (location.pathname === target) return;
    const rest = new URLSearchParams(searchParams);
    rest.delete("tab");
    const qs = rest.toString();
    navigate(`${target}${qs ? `?${qs}` : ""}`, { replace: true });
  }, [searchParams, location.pathname, user.is_admin, navigate]);

  // The accounts error badge refreshes whenever the Accounts route is open.
  useEffect(() => {
    if (location.pathname.startsWith("/accounts")) loadAccountErrors();
  }, [location.pathname, loadAccountErrors]);

  const running = progress?.running ?? false;

  async function syncAll() {
    const err = await syncAllStart();
    if (err) toast.error(err);
    else toast.info("Sync started");
  }

  return (
    <div
      className={`min-h-screen ${ambient ? "ambient-default" : ""}`}
      data-motion={motionPref === "full" ? undefined : motionPref}
    >
      {/* Invisible until focused. Without it the first Tab on every page
          walks the header and all eight nav tabs before reaching content. */}
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <AppBackground />
      {/* Game-detail art lives at the shell level (not inside <main>), so it
          cross-fades independently and <main> is free to transform. The scrim
          keeps the header/summary readable over the art on those routes —
          without it they ghost through the translucent backdrop. */}
      <RouteBackdrop />
      {matchPath("/games/:id", location.pathname) && (
        <div
          aria-hidden
          data-testid="route-scrim"
          className="pointer-events-none fixed inset-x-0 top-0 -z-5 h-48 bg-gradient-to-b from-ink-950 via-ink-950/75 to-transparent"
        />
      )}
      {/* pb-24 below sm is the clearance for the fixed bottom tab bar (Nav
          becomes one there); sm:py-6 restores the desktop box exactly. */}
      <div className="mx-auto max-w-6xl px-3 pt-4 pb-24 sm:px-4 sm:py-6">
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Trophy
              size={20}
              className="text-accent accent-glow"
            />
            <span className="bg-gradient-to-r from-accent to-accent-violet bg-clip-text text-lg font-bold tracking-tight text-transparent">
              Achievist
            </span>
          </div>
          <div className="flex items-center gap-2">
            <CommandPalette />
            {/* On a phone the sync action is this icon instead of the full
                width button that sits under the summary at sm+: the first
                screenful belongs to the tab content, not to a button row.
                sm:hidden, not a conditional render, so the labelled button and
                this one are never both in the accessibility tree. */}
            <button
              onClick={syncAll}
              disabled={running}
              aria-label="Sync all"
              title="Sync all"
              data-testid="sync-all-icon"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line/40 bg-ink-900/40 text-muted backdrop-blur-sm transition hover:bg-ink-800/60 hover:text-slate-200 disabled:opacity-60 sm:hidden"
            >
              <RefreshCw size={14} className={running ? "animate-spin" : ""} />
            </button>
            {/* aria-label as well as title: below sm the username span is
                display:none, which would leave this an unnamed icon button. */}
            <button
              onClick={logout}
              title={`Log out (${user.username})`}
              aria-label={`Log out (${user.username})`}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line/40 bg-ink-900/40 px-2.5 py-1.5 text-xs font-medium text-muted backdrop-blur-sm transition hover:bg-ink-800/60 hover:text-slate-200"
            >
              <LogOut size={13} />
              {/* The username is what a 390px header drops first: the icon and
                  the title still say what the button does. */}
              <span className="hidden sm:inline">{user.username}</span>
            </button>
          </div>
        </div>

        {summary && <SummaryBar summary={summary} />}

        {/* Below sm both children leave the flow — Nav is the fixed bottom tab
            bar and this labelled button is an icon in the header — so the row
            collapses to zero height on a phone and sm:mt-5 restores the
            desktop spacing. */}
        <div className="flex flex-col gap-3 sm:mt-5 sm:flex-row sm:items-center sm:justify-between">
          <Nav tab={tab} accountErrors={accountErrors} isAdmin={user.is_admin} />
          {/* shrink-0/nowrap/min-w: the tab bar is wide enough — and grew by a
              tab when Home landed — that on a mid-width viewport flex would
              otherwise squeeze this button until "Sync all" wrapped; the
              min-width keeps "Sync all" and "Syncing…" the same size so the
              nav row doesn't reflow while a sync runs. max-sm:hidden (not
              `hidden sm:inline-flex`): the skin already sets display, and this
              way no desktop rule is ever emitted for it. */}
          <Button
            onClick={syncAll}
            disabled={running}
            className="max-sm:hidden w-full min-w-28 shrink-0 whitespace-nowrap sm:w-auto"
          >
            <RefreshCw size={15} className={running ? "animate-spin" : ""} />
            {running ? "Syncing…" : "Sync all"}
          </Button>
        </div>

        {running && progress && (
          <div className="mt-3 flex flex-wrap gap-2 text-xs text-muted">
            {Object.entries(progress.platforms).map(([plat, s]) => (
              <span key={plat} className="rounded-md bg-ink-850 px-2 py-1">
                {plat}: {s.status}
                {s.games_seen ? ` · ${s.games_seen} games` : ""}
              </span>
            ))}
          </div>
        )}

        {/* key={location.pathname}: every route change remounts the pane, so
            AnimatePresence fades/slides the old page out and the new one in —
            tab switches AND routed pages (/games/:id) alike. <main> may carry
            a transform now: the game backdrop moved to the shell-level
            RouteBackdrop, so there is no fixed layer left inside <main> for a
            transform to trap: a transformed ancestor becomes the containing
            block for fixed descendants. The bottom tab bar above and
            BackToTop below stay out here for that same reason. */}
        <AnimatePresence mode="wait">
          <motion.main
            ref={mainRef}
            id="main"
            tabIndex={-1}
            key={location.pathname}
            className="mt-6"
            {...PAGE_ENTER}
            transition={pageTrans}
          >
            <Routes location={location}>
              <Route path="/" element={<HomePage />} />
              <Route path="/games" element={<GamesPage summary={summary} />} />
              <Route path="/games/:id" element={<GameDetailPage />} />
              <Route path="/achievements" element={<AchievementsPage />} />
              <Route path="/activity" element={<ActivityPage />} />
              <Route path="/accounts" element={<AccountsPage />} />
              <Route
                path="/statistics"
                element={
                  <Suspense fallback={<div className="py-16 text-center text-muted">Loading…</div>}>
                    <StatisticsPage />
                  </Suspense>
                }
              />
              <Route path="/leaderboard" element={<LeaderboardPage />} />
              <Route path="/leaderboard/games/:id" element={<GameComparePage />} />
              <Route
                path="/preferences"
                element={<PreferencesPage />}
              />
              <Route
                path="/maintenance"
                element={user.is_admin ? <MaintenancePage isAdmin={user.is_admin} /> : <Navigate to="/" replace />}
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </motion.main>
        </AnimatePresence>
      </div>
      <BackToTop />
    </div>
  );
}
