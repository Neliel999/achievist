import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Check, Gamepad2, Pencil } from "lucide-react";
import { api } from "../../api";
import { SectionHeading, Surface } from "../../components/ui";
import { WidgetPicker } from "../../components/WidgetPicker";
import { WidgetShell } from "../../components/WidgetShell";
import {
  widgetById,
  widgetPrefs,
  widgetSetting,
  widgetSpan,
  type QuickWinItem,
  type WidgetContext,
  type WidgetId,
} from "../../widgets/registry";
import { useHomeLayout } from "../../widgets/useHomeLayout";
import type {
  ChaseListItem,
  FamilyUnlockEvent,
  Game,
  MilestonesResponse,
  PlatformSummary,
  WidgetSettings,
} from "../../types";

/**
 * The dashboard: what to play next, what's nearly done, and what just landed.
 *
 * These panels started out bolted onto the Statistics page, then became a
 * fixed stack here. Now they come out of the widget registry
 * (widgets/registry.tsx) in whatever order the player saved — add, move and
 * remove happen in customize mode, and the layout lives on their user row so
 * it follows them between devices.
 *
 * Everything one widget needs is fetched here, once, and handed to the
 * widgets as data: a widget is a pure function of `WidgetContext`, so
 * reordering the grid never re-runs a request.
 */
/**
 * How many columns the dashboard grid has at the current viewport, so a
 * widget's width span never exceeds the grid (a `span 6` item in a 1-column
 * grid would create implicit columns and break the layout). jsdom has no
 * matchMedia, so listeners are optional and the initial read uses innerWidth.
 */
function useGridCols(): number {
  const [cols, setCols] = useState(() =>
    typeof window === "undefined" ? 6 : window.innerWidth >= 1024 ? 6 : window.innerWidth >= 640 ? 2 : 1,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const lg = window.matchMedia("(min-width: 1024px)");
    const sm = window.matchMedia("(min-width: 640px)");
    const update = () => setCols(lg.matches ? 6 : sm.matches ? 2 : 1);
    update();
    lg.addEventListener("change", update);
    sm.addEventListener("change", update);
    return () => {
      lg.removeEventListener("change", update);
      sm.removeEventListener("change", update);
    };
  }, []);
  return cols;
}

export function HomePage() {
  const navigate = useNavigate();
  const {
    layout,
    visibleIds,
    isCustomizing,
    saving,
    startCustomizing,
    stopCustomizing,
    setVisible,
    move,
    reorder,
    reset,
    setPrefs,
  } = useHomeLayout();
  const gridCols = useGridCols();

  const [milestones, setMilestones] = useState<MilestonesResponse | null>(null);
  const [quickWins, setQuickWins] = useState<QuickWinItem[]>([]);
  const [chaseList, setChaseList] = useState<ChaseListItem[]>([]);
  const [recentGames, setRecentGames] = useState<Game[]>([]);
  const [recentUnlocks, setRecentUnlocks] = useState<FamilyUnlockEvent[]>([]);
  const [byPlatform, setByPlatform] = useState<PlatformSummary[]>([]);
  const [hasAnyAccount, setHasAnyAccount] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [dragging, setDragging] = useState<WidgetId | null>(null);
  const [dropTarget, setDropTarget] = useState<WidgetId | null>(null);
  const [settingsOpenId, setSettingsOpenId] = useState<WidgetId | null>(null);
  // Live span while an edge/corner drag is in flight; committed on release.
  const [resizePreview, setResizePreview] = useState<{ id: WidgetId; w: number; h: number } | null>(null);
  const gridRef = useRef<HTMLDivElement | null>(null);

  const GAP = 16;
  const ROW_H = 88;
  const getGridMetrics = () => {
    const w = gridRef.current?.clientWidth ?? 0;
    return { cellW: w > 0 ? (w - (gridCols - 1) * GAP) / gridCols : 0, rowH: ROW_H, gap: GAP };
  };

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

      {/* Saving is debounced, so it can be in flight while the pointer is
          somewhere else entirely; a live region is the only way that reaches a
          screen reader without stealing focus. */}
      <span aria-live="polite" className="sr-only">
        {saving ? "Saving your Home layout" : ""}
      </span>

      {isCustomizing && (
        <WidgetPicker
          visibleIds={visibleIds}
          onToggle={setVisible}
          onReset={reset}
        />
      )}

      {visibleIds.length === 0 && (
        <Surface className="p-4 text-sm text-muted">
          Your dashboard is empty.{" "}
          {isCustomizing
            ? "Tick a widget above to put it back."
            : "Hit Customize to choose what goes here."}
        </Surface>
      )}

      {nothingTracked && visibleIds.length > 0 && (
        <div className="rounded-card border border-line bg-ink-850 p-4 text-sm text-muted">
          Nothing synced yet — hit <span className="font-medium text-slate-200">Sync all</span> to pull in your
          library, and this page will fill up with what to play next.
        </div>
      )}

      <div
        ref={gridRef}
        className="grid gap-4"
        style={{
          gridTemplateColumns: `repeat(${gridCols}, minmax(0, 1fr))`,
          gridAutoRows: `${ROW_H}px`,
          gridAutoFlow: "dense",
        }}
        // Dropping on the grid itself (not on a card) moves the widget to the
        // end — the dense flow then packs whatever fits next to it.
        onDragOver={(e) => {
          if (dragging) e.preventDefault();
        }}
        onDrop={(e) => {
          e.preventDefault();
          const last = visibleIds[visibleIds.length - 1];
          if (dragging && last && dragging !== last) reorder(dragging, last);
          setDragging(null);
          setDropTarget(null);
        }}
      >
        {visibleIds.map((id, index) => {
          const widget = widgetById(id);
          if (!widget) return null;
          const prefs = widgetPrefs(layout, id);
          const span = resizePreview?.id === id
            ? { w: resizePreview.w, h: resizePreview.h }
            : widgetSpan(layout, id);
          const body = widget.render(ctx, prefs);
          // An empty panel is dropped before it ever draws its frame — except
          // in customize mode, where an empty panel still has to be visible to
          // be moved or removed.
          if (!body && !isCustomizing) return null;

          return (
            <WidgetShell
              key={id}
              style={{
                gridColumn: `span ${Math.min(span.w, gridCols)}`,
                gridRow: `span ${span.h}`,
              }}
              fill
              span={span}
              getGridMetrics={getGridMetrics}
              onResizePreview={(w, h) => setResizePreview({ id, w, h })}
              onResizeCommit={(w, h) => {
                setResizePreview(null);
                setPrefs(id, { w, h });
              }}
              settingsSpec={widget.settings}
              settingsValues={(prefs.settings ?? {}) as Record<string, number | string>}
              onSetting={(key, value) =>
                setPrefs(id, { settings: { ...(prefs.settings ?? {}), [key]: value } as WidgetSettings })
              }
              settingsOpen={settingsOpenId === id}
              onToggleSettings={() => setSettingsOpenId(settingsOpenId === id ? null : id)}
              title={widget.title}
              icon={widget.icon}
              framed={widget.framed !== false}
              customizing={isCustomizing}
              dragging={dragging === id}
              isDropTarget={dropTarget === id && dragging !== id}
              onDragStart={(e) => {
                // Firefox won't start a drag at all unless some data is
                // attached to the transfer; the payload itself is unused (the
                // dragged widget is held in state).
                e.dataTransfer?.setData("text/plain", id);
                setDragging(id);
              }}
              onDragOver={(e) => {
                if (!dragging || dragging === id) return;
                // Only preventDefault marks this element as a valid drop
                // target; without it the browser shows "no drop" and the drop
                // event never fires.
                e.preventDefault();
                if (dropTarget !== id) setDropTarget(id);
              }}
              onDrop={(e) => {
                e.preventDefault();
                // don't let the drop bubble to the grid container, which
                // would interpret the same drop as "move to the end"
                e.stopPropagation();
                if (dragging && dragging !== id) reorder(dragging, id);
                setDragging(null);
                setDropTarget(null);
              }}
              onDragEnd={() => {
                setDragging(null);
                setDropTarget(null);
              }}
              onMoveUp={() => move(id, -1)}
              onMoveDown={() => move(id, 1)}
              canMoveUp={index > 0}
              canMoveDown={index < visibleIds.length - 1}
              onHide={() => setVisible(id, false)}
            >
              {body ?? <p className="text-sm text-muted">{widget.emptyHint}</p>}
            </WidgetShell>
          );
        })}
      </div>
    </div>
  );
}
