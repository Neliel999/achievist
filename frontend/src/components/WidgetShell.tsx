import type { CSSProperties, ReactNode } from "react";
import { ChevronDown, ChevronUp, GripVertical, SlidersHorizontal, X } from "lucide-react";
import { Surface } from "./ui";
import { WidgetSettings } from "./WidgetSettings";
import { MAX_H, MAX_W } from "../widgets/registry";
import type { WidgetSettingSpec } from "../widgets/types";

export type ResizeDir = "wider" | "narrower" | "taller" | "shorter";

/**
 * One widget's frame: title bar, its body, and — only in customize mode —
 * the controls that move or remove it.
 *
 * Reordering is offered twice on purpose. Native HTML5 drag-and-drop is the
 * fast path with a mouse, but it is unusable with a keyboard, awkward on
 * touch, and invisible to a screen reader, so the up/down buttons are the
 * real controls and the drag handle is a decoration for the pointer users.
 * That is also why the handle is not a button: it does nothing on click or
 * Enter, and an element that announces itself as a button and then ignores
 * Enter is worse than no affordance at all.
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
  onResize,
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
  /** Current spans, for disabling resize buttons at the bounds. */
  span?: { w: number; h: number };
  onResize?: (dir: ResizeDir) => void;
  settingsSpec?: WidgetSettingSpec[];
  settingsValues?: Record<string, number | string>;
  onSetting?: (key: string, value: number | string) => void;
  settingsOpen?: boolean;
  onToggleSettings?: () => void;
}) {
  const control =
    "flex h-7 w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-ink-800";

  const resizeBtn =
    "flex h-7 min-w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 px-1 text-[11px] font-semibold text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-ink-800";

  return (
    <Surface
      variant={framed ? "solid" : "glass"}
      style={style}
      className={`${framed ? "" : "border-transparent bg-transparent"} ${
        fill ? "flex h-full flex-col overflow-hidden" : ""
      } ${dragging ? "opacity-50" : ""} ${isDropTarget ? "ring-2 ring-accent/60" : ""}`}
      // Drag lives on the wrapper so the whole card is the drag source; the
      // handler is a no-op outside customize mode, where `draggable` is off.
      draggable={customizing}
      onDragStart={onDragStart}
      onDragOver={onDragOver}
      onDrop={onDrop}
      onDragEnd={onDragEnd}
    >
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
            {onResize && span && (
              <span className="flex items-center gap-0.5" role="group" aria-label={`Resize ${title}`}>
                <button
                  type="button"
                  onClick={() => onResize("narrower")}
                  disabled={span.w <= 1}
                  aria-label={`Make ${title} narrower`}
                  className={resizeBtn}
                >
                  W−
                </button>
                <button
                  type="button"
                  onClick={() => onResize("wider")}
                  disabled={span.w >= MAX_W}
                  aria-label={`Make ${title} wider`}
                  className={resizeBtn}
                >
                  W+
                </button>
                <button
                  type="button"
                  onClick={() => onResize("shorter")}
                  disabled={span.h <= 1}
                  aria-label={`Make ${title} shorter`}
                  className={resizeBtn}
                >
                  H−
                </button>
                <button
                  type="button"
                  onClick={() => onResize("taller")}
                  disabled={span.h >= MAX_H}
                  aria-label={`Make ${title} taller`}
                  className={resizeBtn}
                >
                  H+
                </button>
              </span>
            )}
            {settingsSpec && settingsSpec.length > 0 && onSetting && (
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
      {customizing && settingsOpen && settingsSpec && onSetting && (
        <WidgetSettings specs={settingsSpec} values={settingsValues ?? {}} onChange={onSetting} />
      )}
      <div className={`${framed ? "p-4 pt-2" : "pb-1"} ${fill ? "min-h-0 flex-1 overflow-y-auto" : ""}`}>
        {children}
      </div>
    </Surface>
  );
}
