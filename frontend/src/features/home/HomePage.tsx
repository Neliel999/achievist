import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Check, Gamepad2, Pencil } from "lucide-react";
import { api } from "../../api";
import { SectionHeading } from "../../components/ui";
import { Dashboard } from "../../dashboard/Dashboard";
import { widgetSetting, WIDGETS, type QuickWinItem, type WidgetContext } from "../../widgets/registry";
import { useHomeLayout } from "../../widgets/useHomeLayout";
import type {
  ChaseListItem,
  FamilyUnlockEvent,
  Game,
  MilestonesResponse,
  PlatformSummary,
} from "../../types";

/**
 * The dashboard: what to play next, what's nearly done, and what just landed.
 *
 * These panels started out bolted onto the Statistics page, then became a
 * fixed stack here. Now they come out of the widget registry
 * (widgets/registry.tsx) and render through the generic Dashboard
 * (dashboard/Dashboard.tsx) in whatever arrangement the player saved — add,
 * move, resize and remove happen in customize mode, and the layout lives on
 * their user row so it follows them between devices.
 *
 * Everything one widget needs is fetched here, once, and handed to the
 * widgets as data: a widget is a pure function of `WidgetContext`, so
 * reordering the grid never re-runs a request.
 */
export function HomePage() {
  const navigate = useNavigate();
  const dash = useHomeLayout();
  const { layout, isCustomizing, startCustomizing, stopCustomizing } = dash;

  const [milestones, setMilestones] = useState<MilestonesResponse | null>(null);
  const [quickWins, setQuickWins] = useState<QuickWinItem[]>([]);
  const [chaseList, setChaseList] = useState<ChaseListItem[]>([]);
  const [recentGames, setRecentGames] = useState<Game[]>([]);
  const [recentUnlocks, setRecentUnlocks] = useState<FamilyUnlockEvent[]>([]);
  const [byPlatform, setByPlatform] = useState<PlatformSummary[]>([]);
  const [hasAnyAccount, setHasAnyAccount] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);

  // The recent-unlocks widget's look-back window, from its saved settings
  // (default 7 days — the server clamps to 1..90).
  const unlocksDays = widgetSetting(layout, "recent-unlocks", "days") ?? 7;

  useEffect(() => {
    const accounts = api
      .accounts()
      .then((a) => setHasAnyAccount(a.length > 0))
      .catch(() => setHasAnyAccount(null));

    const milestonesReq = api.milestones().then(setMilestones).catch(() => setMilestones(null));

    const wins = api
      .games({ sort: "completion", completion: "in_progress", page_size: 200 })
      .then((r) => {
        setQuickWins(
          r.games
            .map((g) => ({
              platform_game_id: g.platform_game_id,
              name: g.name,
              platform: g.platform,
              icon_url: g.icon_url,
              earned_achievements: g.earned_achievements,
              total_achievements: g.total_achievements,
              completion_pct: g.completion_pct,
              remaining: g.total_achievements - g.earned_achievements,
            }))
            .sort((a, b) => a.remaining - b.remaining)
            .slice(0, 8),
        );
      })
      .catch(() => setQuickWins([]));

    const chase = api.chaseList().then(setChaseList).catch(() => setChaseList([]));

    // "recent" sorts last_played_at DESC NULLS LAST, so the rows with a date
    // are the games you actually touched, newest first. Twenty rows back the
    // last-played carousel (its `count` setting caps what it shows).
    const recent = api
      .games({ sort: "recent", page_size: 20 })
      .then((r) => {
        const played = r.games.filter((g) => g.last_played_at).slice(0, 20);
        setRecentGames(played);
      })
      .catch(() => setRecentGames([]));

    const platforms = api
      .summary()
      .then((s) => setByPlatform(s.by_platform))
      .catch(() => setByPlatform([]));

    Promise.allSettled([accounts, milestonesReq, wins, chase, recent, platforms]).finally(() =>
      setLoading(false),
    );
  }, []);

  // The unlock feed is DB-backed with an explicit day window, so changing the
  // widget's "days" setting refetches with the new window.
  useEffect(() => {
    let cancelled = false;
    api
      .familyRecent(unlocksDays, 10)
      .then((r) => {
        if (!cancelled) setRecentUnlocks(r.events);
      })
      .catch(() => {
        if (!cancelled) setRecentUnlocks([]);
      });
    return () => {
      cancelled = true;
    };
  }, [unlocksDays]);

  if (loading) return <div className="py-16 text-center text-muted">Loading…</div>;

  if (hasAnyAccount === false) {
    return (
      <div className="py-16 text-center">
        <Gamepad2 size={32} className="mx-auto mb-3 text-faint" />
        <div className="text-muted">No accounts connected yet.</div>
        <div className="mt-1 text-sm text-faint">Head to the Accounts tab to connect a platform.</div>
      </div>
    );
  }

  const ctx: WidgetContext = {
    milestones,
    quickWins,
    chaseList,
    lastPlayed: recentGames[0] ?? null,
    recentGames,
    recentUnlocks,
    byPlatform,
    navigate,
  };

  const nothingTracked =
    quickWins.length === 0 &&
    chaseList.length === 0 &&
    !milestones?.achievements.reached.length &&
    !milestones?.mastered.reached.length;

  return (
    <div className="space-y-6">
      <div className="animate-fade-up flex items-start justify-between gap-3">
        <div className="min-w-0">
          <SectionHeading as="h1" size="lg" gradient>
            Welcome back
          </SectionHeading>
          <p className="mt-1 text-sm text-muted">
            What to play next, what's nearly done, and what just landed.
          </p>
        </div>
        <button
          type="button"
          onClick={isCustomizing ? stopCustomizing : startCustomizing}
          aria-pressed={isCustomizing}
          className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
            isCustomizing
              ? "border-accent/50 bg-accent/15 text-accent"
              : "border-line/40 bg-ink-900/40 text-muted hover:bg-ink-800/60 hover:text-slate-200"
          }`}
        >
          {isCustomizing ? <Check size={13} /> : <Pencil size={13} />}
          {isCustomizing ? "Done" : "Customize"}
        </button>
      </div>

      {nothingTracked && dash.visibleIds.length > 0 && (
        <div className="rounded-card border border-line bg-ink-850 p-4 text-sm text-muted">
          Nothing synced yet — hit <span className="font-medium text-slate-200">Sync all</span> to pull in your
          library, and this page will fill up with what to play next.
        </div>
      )}

      <Dashboard widgets={WIDGETS} ctx={ctx} dash={dash} />
    </div>
  );
}
