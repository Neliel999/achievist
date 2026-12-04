import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Check, Gamepad2, Pencil } from "lucide-react";
import { api } from "../../api";
import { SectionHeading, Surface } from "../../components/ui";
import { WidgetPicker } from "../../components/WidgetPicker";
import { WidgetShell } from "../../components/WidgetShell";
import { widgetById, type QuickWinItem, type WidgetContext, type WidgetId } from "../../widgets/registry";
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
 * (widgets/registry.tsx) in whatever order the player saved — add, move and
 * remove happen in customize mode, and the layout lives on their user row so
 * it follows them between devices.
 *
 * Everything one widget needs is fetched here, once, and handed to the
 * widgets as data: a widget is a pure function of `WidgetContext`, so
 * reordering the grid never re-runs a request.
 */
export function HomePage() {
  const navigate = useNavigate();
  const {
    visibleIds,
    isCustomizing,
    saving,
    startCustomizing,
    stopCustomizing,
    setVisible,
    move,
    reorder,
    reset,
  } = useHomeLayout();

  const [milestones, setMilestones] = useState<MilestonesResponse | null>(null);
  const [quickWins, setQuickWins] = useState<QuickWinItem[]>([]);
  const [chaseList, setChaseList] = useState<ChaseListItem[]>([]);
  const [lastPlayed, setLastPlayed] = useState<Game | null>(null);
  const [recentUnlocks, setRecentUnlocks] = useState<FamilyUnlockEvent[]>([]);
  const [byPlatform, setByPlatform] = useState<PlatformSummary[]>([]);
  const [hasAnyAccount, setHasAnyAccount] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [dragging, setDragging] = useState<WidgetId | null>(null);
  const [dropTarget, setDropTarget] = useState<WidgetId | null>(null);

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

    // "recent" sorts last_played_at DESC NULLS LAST, so the first row with a
    // date is the game you actually touched last — a library of never-played
    // games still yields null rather than an arbitrary title.
    const recent = api
      .games({ sort: "recent", page_size: 5 })
      .then((r) => setLastPlayed(r.games.find((g) => g.last_played_at) ?? null))
      .catch(() => setLastPlayed(null));

    // The same feed App.tsx polls for its unlock toasts, read as a list. The
    // server hands it back oldest-first (it's an append buffer), so this
    // reverses before taking the newest few.
    const unlocks = api
      .familyActivity("")
      .then((r) => setRecentUnlocks([...r.events].reverse().slice(0, 5)))
      .catch(() => setRecentUnlocks([]));

    const platforms = api
      .summary()
      .then((s) => setByPlatform(s.by_platform))
      .catch(() => setByPlatform([]));

    Promise.allSettled([accounts, milestonesReq, wins, chase, recent, unlocks, platforms]).finally(() =>
      setLoading(false),
    );
  }, []);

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
    lastPlayed,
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

      <div className="space-y-4">
        {visibleIds.map((id, index) => {
          const widget = widgetById(id);
          if (!widget) return null;
          const body = widget.render(ctx);
          // An empty panel is dropped before it ever draws its frame — except
          // in customize mode, where an empty panel still has to be visible to
          // be moved or removed.
          if (!body && !isCustomizing) return null;

          return (
            <WidgetShell
              key={id}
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
