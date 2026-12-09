import { useEffect, useState, type ReactNode } from "react";
import ReactGridLayout, { WidthProvider } from "react-grid-layout";
import type { Layout as RGLLayoutItem } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import { Surface } from "../../../components/ui";
import { WidgetPicker } from "./WidgetPicker";
import { WidgetShell } from "./WidgetShell";
import { GRID_COLS, MAX_H, MAX_W, gridItemsFor, widgetPrefs, widgetSpan } from "./layout";
import type { DashboardController } from "./useDashboardLayout";
import type { WidgetDefinition } from "./types";
import type { WidgetSettings } from "../../../types";

const MeasuredGrid = WidthProvider(ReactGridLayout);

/** Row height + gap of the drag grid, matching the old CSS grid (gap-4 = 16px). */
const ROW_H = 88;
const GAP = 16;

/**
 * How many columns the dashboard grid has at the current viewport, so a
 * widget's width span never exceeds the grid. jsdom has no matchMedia, so
 * listeners are optional and the initial read uses innerWidth.
 */
function useGridCols(): number {
  const [cols, setCols] = useState(() =>
    typeof window === "undefined" ? GRID_COLS : window.innerWidth >= 1024 ? GRID_COLS : window.innerWidth >= 640 ? 2 : 1,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const lg = window.matchMedia("(min-width: 1024px)");
    const sm = window.matchMedia("(min-width: 640px)");
    const update = () => setCols(lg.matches ? GRID_COLS : sm.matches ? 2 : 1);
    // No immediate update(): the initial read comes from innerWidth above.
    // dev's test setup stubs matchMedia with matches:false, which would
    // otherwise collapse the grid to one column in jsdom on mount.
    lg.addEventListener("change", update);
    sm.addEventListener("change", update);
    return () => {
      lg.removeEventListener("change", update);
      sm.removeEventListener("change", update);
    };
  }, []);
  return cols;
}

/**
 * A customizable dashboard grid, generic over the page's widget catalog: the
 * page declares its widgets and hands over a context object (fetched once),
 * and this renders them on a drag grid — reorder by dragging a card's title
 * bar across rows, resize from the corner handle, both only in customize
 * mode — with the picker, the empty state and the save indicator.
 *
 * Placement is engine-owned (react-grid-layout); every drag/resize lands in
 * `applyGrid`, which persists the layout through the page's save function.
 * `width` is injectable for tests (jsdom measures 0).
 */
export function Dashboard<ID extends string, Ctx>({
  widgets,
  ctx,
  dash,
  width,
}: {
  widgets: readonly WidgetDefinition<ID, Ctx>[];
  ctx: Ctx;
  dash: DashboardController<ID>;
  /** Test hook: fixed grid width instead of the measured container. */
  width?: number;
}) {
  const { layout, visibleIds, isCustomizing, saving, setVisible, move, applyGrid, reset, setPrefs } = dash;
  const gridCols = useGridCols();
  const [settingsOpenId, setSettingsOpenId] = useState<ID | null>(null);

  const items = gridItemsFor(layout, visibleIds).map((it) => ({
    i: it.id,
    x: it.x,
    y: it.y,
    w: it.w,
    h: it.h,
    minW: 1,
    maxW: Math.min(MAX_W, gridCols),
    minH: 1,
    maxH: MAX_H,
  }));

  const onLayoutChange = (next: RGLLayoutItem[]) => {
    applyGrid(
      next.map((it) => ({
        id: it.i as ID,
        x: Math.min(Math.max(it.x, 0), Math.max(gridCols - 1, 0)),
        y: Math.max(it.y, 0),
        w: Math.min(Math.max(it.w, 1), gridCols),
        h: Math.min(Math.max(it.h, 1), MAX_H),
      })),
    );
  };

  const cells: ReactNode = visibleIds.map((id) => {
    const widget = widgets.find((w) => w.id === id);
    if (!widget) return null;
    const prefs = widgetPrefs(layout, id);
    const span = widgetSpan(layout, id);
    const body = widget.render(ctx, prefs);
    // An empty panel is dropped before it ever draws its frame — except
    // in customize mode, where an empty panel still has to be visible to
    // be moved or removed.
    if (!body && !isCustomizing) return null;
    const pos = items.find((i) => i.i === (id as string));
    return (
      <div
        key={id}
        className="dashboard-cell min-h-0"
        data-widget={id}
        data-x={pos?.x}
        data-y={pos?.y}
        data-w={span.w}
        data-h={span.h}
      >
        <WidgetShell
          title={widget.title}
          icon={widget.icon}
          tone={widget.tone}
          framed={widget.framed !== false}
          customizing={isCustomizing}
          span={span}
          onResizeCommit={(w, h) => setPrefs(id, { w, h })}
          settingsSpec={widget.settings}
          settingsValues={(prefs.settings ?? {}) as Record<string, number | string>}
          onSetting={(key, value) =>
            setPrefs(id, { settings: { ...(prefs.settings ?? {}), [key]: value } as WidgetSettings })
          }
          settingsOpen={settingsOpenId === id}
          onToggleSettings={() => setSettingsOpenId(settingsOpenId === id ? null : id)}
          onMoveUp={() => move(id, -1)}
          onMoveDown={() => move(id, 1)}
          canMoveUp={visibleIds.indexOf(id) > 0}
          canMoveDown={visibleIds.indexOf(id) < visibleIds.length - 1}
          onHide={() => setVisible(id, false)}
        >
          {body ?? <p className="text-sm text-muted">{widget.emptyHint}</p>}
        </WidgetShell>
      </div>
    );
  });

  const gridProps = {
    className: "layout",
    cols: gridCols,
    rowHeight: ROW_H,
    margin: [GAP, GAP] as [number, number],
    containerPadding: [0, 0] as [number, number],
    layout: items,
    onLayoutChange,
    isDraggable: isCustomizing,
    isResizable: isCustomizing,
    draggableHandle: ".dashboard-drag-handle",
    // bottom edge, right edge, corner — the affordances dashboard users expect
    resizeHandles: ["s", "e", "se"] as Array<"s" | "e" | "se">,
    compactType: "vertical" as const,
  };

  return (
    <>
      {/* Saving is debounced, so it can be in flight while the pointer is
          somewhere else entirely; a live region is the only way that reaches
          a screen reader without stealing focus. */}
      <span aria-live="polite" className="sr-only">
        {saving ? "Saving your dashboard layout" : ""}
      </span>

      {isCustomizing && (
        <WidgetPicker widgets={widgets} visibleIds={visibleIds} onToggle={setVisible} onReset={reset} />
      )}

      {visibleIds.length === 0 && (
        <Surface className="p-4 text-sm text-muted">
          Your dashboard is empty.{" "}
          {isCustomizing ? "Tick a widget above to put it back." : "Hit Customize to choose what goes here."}
        </Surface>
      )}

      {/* In customize mode the grid gets extra empty space below the last row:
          a pointer can't leave the window, so without it the bottommost
          widget's resize handle often sits at the very bottom edge of the
          viewport after scrolling and there is no room to drag it down. */}
      <div className={isCustomizing ? "dashboard-customizing" : undefined}>
        {width !== undefined ? (
          <ReactGridLayout {...gridProps} width={width}>
            {cells}
          </ReactGridLayout>
        ) : (
          <MeasuredGrid {...gridProps}>{cells}</MeasuredGrid>
        )}
      </div>
    </>
  );
}
