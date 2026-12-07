import { useEffect, useState, useCallback, useRef, lazy, Suspense } from "react";
import { matchPath, Navigate, Route, Routes, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { LogOut, RefreshCw, Trophy } from "lucide-react";
import { api } from "./api";
import type { Summary, SyncProgress } from "./types";
import { useAuth } from "./lib/auth";
import { AppBackground } from "./components/AppBackground";
import { RouteBackdrop } from "./components/RouteBackdrop";
import { Nav, visibleTabs, type Tab } from "./components/Nav";
import { SummaryBar } from "./components/SummaryBar";
import { BackToTop } from "./components/BackToTop";
import { CommandPalette } from "./components/CommandPalette";
import { useToast } from "./components/Toast";
import { primaryButtonClass } from "./components/ui";
import { HomePage } from "./pages/HomePage";
import { GamesPage } from "./pages/GamesPage";
import { AchievementsPage } from "./pages/AchievementsPage";
import { ActivityPage } from "./pages/ActivityPage";
import { AccountsPage } from "./pages/AccountsPage";
import { LeaderboardPage } from "./pages/LeaderboardPage";
import { MaintenancePage } from "./pages/MaintenancePage";
import { GameDetailPage } from "./pages/GameDetailPage";
import { GameComparePage } from "./pages/GameComparePage";

// Statistics pulls in recharts (~340 kB); load it only when the tab is opened.
const StatisticsPage = lazy(() =>
  import("./pages/StatisticsPage").then((m) => ({ default: m.StatisticsPage })),
);

/** The nav pill for a path: /games/123 still highlights Games, /leaderboard/games/1 Leaderboard. */
function tabFromPath(pathname: string, isAdmin: boolean): Tab {
  const seg = pathname.split("/")[1] as Tab | "";
  return seg && visibleTabs(isAdmin).includes(seg as Tab) ? (seg as Tab) : "home";
}

export default function App() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [progress, setProgress] = useState<SyncProgress | null>(null);
  const [accountErrors, setAccountErrors] = useState(0);
  const toast = useToast();
  const wasRunning = useRef(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout } = useAuth();
  const [searchParams] = useSearchParams();
  const reducedMotion = useReducedMotion();
  const tab = tabFromPath(location.pathname, user.is_admin);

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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);

  const loadSummary = useCallback(() => {
    api.summary().then(setSummary).catch(() => setSummary(null));
  }, []);

  const loadAccountErrors = useCallback(() => {
    api.accounts()
      .then((a) => setAccountErrors(a.filter((x) => x.status === "error").length))
      .catch(() => {});
  }, []);

  // Poll for newly-unlocked achievements (from any sync, manual or scheduled)
  // independent of whether a sync is actively running right now, so
  // background scheduled syncs still surface a toast while the tab is open.
  const UNLOCK_CURSOR_KEY = "pantheon.lastUnlockSeen";
  const checkUnlocks = useCallback(async () => {
    try {
      // First time this ships (no stored cursor yet): start from "now" so we
      // don't dump every historical unlock ever buffered as a toast flood.
      if (!localStorage.getItem(UNLOCK_CURSOR_KEY)) {
        localStorage.setItem(UNLOCK_CURSOR_KEY, new Date().toISOString());
        return;
      }
      const since = localStorage.getItem(UNLOCK_CURSOR_KEY) ?? "";
      const { events } = await api.familyActivity(since);
      for (const e of events) {
        const who = e.is_you ? null : e.display_name || e.username;
        toast.achievement({
          name: e.achievement_name || "Achievement unlocked",
          subtitle: (who ? `${who} · ` : "") + e.game_name + (e.points ? ` · ${e.points} pts` : ""),
          icon: e.icon_url,
        });
      }
      if (events.length > 0) {
        localStorage.setItem(UNLOCK_CURSOR_KEY, events[events.length - 1].unlocked_at);
      }
    } catch {
      /* ignore */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    loadSummary();
    loadAccountErrors();
  }, [loadSummary, loadAccountErrors]);

  // poll sync progress while a sync is running
  useEffect(() => {
    let timer: number | undefined;
    const tick = async () => {
      try {
        const p = await api.syncProgress();
        setProgress(p);
        if (p.running) {
          wasRunning.current = true;
          timer = window.setTimeout(tick, 2000);
        } else {
          if (wasRunning.current) {
            const errors = Object.entries(p.platforms).filter(([, s]) => s.status === "error");
            if (errors.length > 0) {
              toast.error(`Sync finished with ${errors.length} error${errors.length > 1 ? "s" : ""}: ${errors.map(([plat]) => plat).join(", ")}`);
            } else if (Object.keys(p.platforms).length > 0) {
              toast.success("Sync complete");
            }
            checkUnlocks();
          }
          wasRunning.current = false;
          loadSummary();
          loadAccountErrors();
        }
      } catch {
        /* ignore */
      }
    };
    tick();
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadSummary, loadAccountErrors, checkUnlocks]);

  // background poll, so scheduled syncs (not just manually-triggered ones)
  // also surface a toast while the tab is open
  useEffect(() => {
    let timer: number | undefined;
    const tick = async () => {
      await checkUnlocks();
      timer = window.setTimeout(tick, 45000);
    };
    timer = window.setTimeout(tick, 45000);
    return () => window.clearTimeout(timer);
  }, [checkUnlocks]);

  const running = progress?.running ?? false;

  async function syncAll() {
    try {
      await api.syncAll();
      toast.info("Sync started");
    } catch (e) {
      toast.error(String(e instanceof Error ? e.message : e));
      return;
    }
    setProgress((p) => (p ? { ...p, running: true } : p));
    const p = await api.syncProgress().catch(() => null);
    if (p) setProgress(p);
  }

  return (
    <div className="min-h-screen ambient-default">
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
      <div className="mx-auto max-w-6xl px-3 py-4 sm:px-4 sm:py-6">
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Trophy
              size={20}
              className="text-accent drop-shadow-[0_0_10px_rgba(91,140,255,0.45)]"
            />
            <span className="bg-gradient-to-r from-accent to-accent-violet bg-clip-text text-lg font-bold tracking-tight text-transparent">
              Achievist
            </span>
          </div>
          <div className="flex items-center gap-2">
          <CommandPalette />
          <button
            onClick={logout}
            title={`Log out (${user.username})`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line/40 bg-ink-900/40 px-2.5 py-1.5 text-xs font-medium text-muted backdrop-blur-sm transition hover:bg-ink-800/60 hover:text-slate-200"
          >
            <LogOut size={13} />
            {user.username}
          </button>
          </div>
        </div>

        {summary && <SummaryBar summary={summary} />}

        <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <Nav
            tab={tab}
            onChange={(t) => navigate(t === "home" ? "/" : `/${t}`)}
            accountErrors={accountErrors}
            isAdmin={user.is_admin}
          />
          {/* shrink-0/nowrap: the tab bar is wide enough — and grew by a tab
              when Home landed — that on a mid-width viewport flex would
              otherwise squeeze this button until "Sync all" wrapped. */}
          <button
            onClick={syncAll}
            disabled={running}
            className={`${primaryButtonClass} w-full shrink-0 whitespace-nowrap sm:w-auto`}
          >
            <RefreshCw size={15} className={running ? "animate-spin" : ""} />
            {running ? "Syncing…" : "Sync all"}
          </button>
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
            transform to trap (the 7ab8910 constraint no longer applies). */}
        <AnimatePresence mode="wait">
          <motion.main
            id="main"
            tabIndex={-1}
            key={location.pathname}
            className="mt-6"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: reducedMotion ? 0 : 0.18, ease: "easeOut" }}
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
