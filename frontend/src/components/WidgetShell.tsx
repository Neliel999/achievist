import { useRef, type CSSProperties, type ReactNode } from "react";
import { ChevronDown, ChevronUp, GripVertical, SlidersHorizontal, X } from "lucide-react";
import { Surface } from "./ui";
import { WidgetSettings } from "./WidgetSettings";
import { MAX_H, MAX_W } from "../widgets/registry";
import type { WidgetSettingSpec } from "../widgets/types";

export interface GridMetrics {
  cellW: number;
  rowH: number;
  gap: number;
}

/**
 * One widget's frame: title bar, its body, and — only in customize mode —
 * the controls that move, resize or remove it.
 *
 * Reordering and resizing are both pointer-first, the way dashboard apps
 * behave: the whole card drags to reorder, and the edges/corner drag to
 * resize. The up/down buttons stay as the keyboard path for reordering, and
 * the settings panel carries width/height steppers for keyboard resizing —
 * the drag handles themselves are decorative (aria-hidden), because an
 * element that announces itself as interactive and ignores Enter is worse
 * than no affordance.
 *
 * `framed={false}` is for widgets that bring their own cards (the milestone
 * tracks) — the title bar and controls stay, the card and its padding go.
 */
export function WidgetShell({
  title,
  icon,
  children,
  customizing = false,
  framed = true,
  dragging = false,
  isDropTarget = false,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
  onMoveUp,
  onMoveDown,
  canMoveUp = false,
  canMoveDown = false,
  onHide,
  style,
  fill = false,
  span,
  onResizePreview,
  onResizeCommit,
  getGridMetrics,
  settingsSpec,
  settingsValues,
  onSetting,
  settingsOpen = false,
  onToggleSettings,
}: {
  title: string;
  icon?: ReactNode;
  children: ReactNode;
  customizing?: boolean;
  framed?: boolean;
  dragging?: boolean;
  isDropTarget?: boolean;
  onDragStart?: (e: React.DragEvent) => void;
  onDragOver?: (e: React.DragEvent) => void;
  onDrop?: (e: React.DragEvent) => void;
  onDragEnd?: (e: React.DragEvent) => void;
  onMoveUp?: () => void;
  onMoveDown?: () => void;
  canMoveUp?: boolean;
  canMoveDown?: boolean;
  onHide?: () => void;
  /** Grid placement, set by the dashboard grid on the card itself. */
  style?: CSSProperties;
  /** Grid mode: the card fills its grid cell and the body scrolls. */
  fill?: boolean;
  /** Current spans, for clamping a drag. */
  span?: { w: number; h: number };
  onResizePreview?: (w: number, h: number) => void;
  onResizeCommit?: (w: number, h: number) => void;
  /** Live grid cell metrics, read from the grid container at drag start. */
  getGridMetrics?: () => GridMetrics;
  settingsSpec?: WidgetSettingSpec[];
  settingsValues?: Record<string, number | string>;
  onSetting?: (key: string, value: number | string) => void;
  settingsOpen?: boolean;
  onToggleSettings?: () => void;
}) {
  const control =
    "flex h-7 w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-ink-800";
  // The gear opens the panel with size steppers (always useful in customize
  // mode — it's the keyboard path to resizing) and any widget settings.
  const hasPanel = (settingsSpec?.length ?? 0) > 0 || !!onResizeCommit;

  // Drag-resize state lives in a ref: pointermove fires far more often than
  // React needs to re-render, and the preview only changes when the cell
  // delta does.
  const resizeStart = useRef<{ x: number; y: number; w: number; h: number; axis: "both" | "x" | "y" } | null>(null);

  const beginResize = (axis: "both" | "x" | "y") => (e: React.PointerEvent) => {
    if (!span || !onResizePreview) return;
    e.preventDefault();
    // jsdom has no PointerEvent, so pointerId may be absent in tests
    if (e.pointerId !== undefined) e.currentTarget.setPointerCapture?.(e.pointerId);
    resizeStart.current = { x: e.clientX ?? 0, y: e.clientY ?? 0, w: span.w, h: span.h, axis };
  };

  const resizeDelta = (e: React.PointerEvent) => {
    const start = resizeStart.current;
    if (!start) return null;
    const m = getGridMetrics?.() ?? { cellW: 0, rowH: 88, gap: 16 };
    // jsdom / zero-width grids: fall back to a fixed px-per-cell estimate so
    // the drag still works without layout.
    const cellW = m.cellW > 0 ? m.cellW : 48;
    const rowH = m.rowH > 0 ? m.rowH + m.gap : 104;
    const cx = Number.isFinite(e.clientX) ? e.clientX : start.x;
    const cy = Number.isFinite(e.clientY) ? e.clientY : start.y;
    const dw = start.axis === "y" ? 0 : Math.round((cx - start.x) / cellW);
    const dh = start.axis === "x" ? 0 : Math.round((cy - start.y) / rowH);
    return {
      w: Math.min(Math.max(start.w + dw, 1), MAX_W),
      h: Math.min(Math.max(start.h + dh, 1), MAX_H),
    };
  };

  const moveResize = (e: React.PointerEvent) => {
    if (!span || !onResizePreview) return;
    const next = resizeDelta(e);
    if (next) onResizePreview(next.w, next.h);
  };

  const endResize = (e: React.PointerEvent) => {
    if (!span || !onResizeCommit) return;
    const next = resizeDelta(e);
    resizeStart.current = null;
    if (e.pointerId !== undefined) e.currentTarget.releasePointerCapture?.(e.pointerId);
    if (next) onResizeCommit(next.w, next.h);
  };

  const handleCls = "absolute z-10 touch-none"; // aria-hidden: pointer-only, keyboard path is the settings panel

  return (
    <Surface
      variant={framed ? "solid" : "glass"}
      style={style}
      className={`${framed ? "" : "border-transparent bg-transparent"} ${fill ? "relative flex h-full flex-col overflow-hidden" : "relative"} ${
        dragging ? "opacity-50" : ""
      } ${isDropTarget ? "ring-2 ring-accent/60" : ""}`}
      // Drag lives on the wrapper so the whole card is the drag source; the
      // handler is a no-op outside customize mode, where `draggable` is off.
      draggable={customizing}
      onDragStart={onDragStart}
      onDragOver={onDragOver}
      onDrop={onDrop}
      onDragEnd={onDragEnd}
    >
      {/* Resize handles: right edge, bottom edge, corner — like every
          dashboard app. Visible only in customize mode. */}
      {customizing && span && onResizeCommit && (
        <>
          <div
            aria-hidden="true"
            data-resize="x"
            className={`${handleCls} right-0 top-0 h-full w-1.5 cursor-ew-resize hover:bg-accent/40`}
            onPointerDown={beginResize("x")}
            onPointerMove={moveResize}
            onPointerUp={endResize}
          />
          <div
            aria-hidden="true"
            data-resize="y"
            className={`${handleCls} bottom-0 left-0 h-1.5 w-full cursor-ns-resize hover:bg-accent/40`}
            onPointerDown={beginResize("y")}
            onPointerMove={moveResize}
            onPointerUp={endResize}
          />
          <div
            aria-hidden="true"
            data-resize="both"
            className={`${handleCls} bottom-0 right-0 h-3.5 w-3.5 cursor-nwse-resize hover:bg-accent/60`}
            onPointerDown={beginResize("both")}
            onPointerMove={moveResize}
            onPointerUp={endResize}
          />
        </>
      )}
      <div
        className={`flex items-center gap-2 px-4 pt-3 ${
          customizing ? "pb-1" : "pb-0"
        } ${framed ? "" : "pl-0 pr-0"}`}
      >
        {icon && <span className="shrink-0 text-faint">{icon}</span>}
        <h2 className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-200">{title}</h2>
        {customizing && (
          <div className="flex shrink-0 items-center gap-1">
            <span
              aria-hidden="true"
              title="Drag to reorder"
              className="flex h-7 w-5 cursor-grab items-center justify-center text-faint active:cursor-grabbing"
            >
              <GripVertical size={14} />
            </span>
            {hasPanel && (
              <button
                type="button"
                onClick={onToggleSettings}
                aria-pressed={settingsOpen}
                aria-label={`Settings for ${title}`}
                className={`${control} ${settingsOpen ? "border-accent/50 bg-accent/15 text-accent" : ""}`}
              >
                <SlidersHorizontal size={14} />
              </button>
            )}
            <button
              type="button"
              onClick={onMoveUp}
              disabled={!canMoveUp}
              aria-label={`Move ${title} up`}
              className={control}
            >
              <ChevronUp size={14} />
            </button>
            <button
              type="button"
              onClick={onMoveDown}
              disabled={!canMoveDown}
              aria-label={`Move ${title} down`}
              className={control}
            >
              <ChevronDown size={14} />
            </button>
            <button
              type="button"
              onClick={onHide}
              aria-label={`Hide ${title}`}
              className={control}
            >
              <X size={14} />
            </button>
          </div>
        )}
      </div>
      {customizing && settingsOpen && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 pb-2" role="group" aria-label="Widget settings">
          {span && onResizeCommit && (
            <>
              <label className="flex items-center gap-1.5 text-xs text-muted">
                <span>Width</span>
                <input
                  type="number"
                  min={1}
                  max={MAX_W}
                  step={1}
                  value={span.w}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    if (Number.isInteger(v)) onResizeCommit(Math.min(Math.max(v, 1), MAX_W), span.h);
                  }}
                  aria-label={`Width of ${title} in columns`}
                  className="h-7 w-16 rounded-md border border-line/70 bg-ink-800 px-1.5 text-xs tabular-nums text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/70"
                />
              </label>
              <label className="flex items-center gap-1.5 text-xs text-muted">
                <span>Height</span>
                <input
                  type="number"
                  min={1}
                  max={MAX_H}
                  step={1}
                  value={span.h}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    if (Number.isInteger(v)) onResizeCommit(span.w, Math.min(Math.max(v, 1), MAX_H));
                  }}
                  aria-label={`Height of ${title} in rows`}
                  className="h-7 w-16 rounded-md border border-line/70 bg-ink-800 px-1.5 text-xs tabular-nums text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/70"
                />
              </label>
            </>
          )}
          {settingsSpec && onSetting && (
            <WidgetSettings specs={settingsSpec} values={settingsValues ?? {}} onChange={onSetting} />
          )}
        </div>
      )}
      <div className={`${framed ? "p-4 pt-2" : "pb-1"} ${fill ? "min-h-0 flex-1 overflow-y-auto" : ""}`}>
        {children}
      </div>
    </Surface>
  );
}
