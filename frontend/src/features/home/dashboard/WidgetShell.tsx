import type { ReactNode } from "react";
import { ChevronDown, ChevronUp, GripVertical, SlidersHorizontal, X } from "lucide-react";
import { Surface } from "../../../components/ui";
import { WidgetIcon } from "./WidgetIcon";
import { WidgetSettings } from "./WidgetSettings";
import { MAX_H, MAX_W } from "./layout";
import type { WidgetSettingSpec, WidgetTone } from "./types";

/**
 * One widget's frame: title bar, its body, and — only in customize mode —
 * the controls that move or remove it.
 *
 * Drag and resize are owned by the grid engine (react-grid-layout): the
 * title bar carries the engine's drag handle (`.dashboard-drag-handle`) and
 * the engine draws its own resize handle on the card's corner, both active
 * only in customize mode. The up/down buttons stay as the keyboard path for
 * reordering, and the settings panel carries width/height steppers for
 * keyboard resizing.
 *
 * `framed={false}` is for widgets that bring their own cards (the milestone
 * tracks) — the title bar and controls stay, the card and its padding go.
 */
export function WidgetShell({
  title,
  icon,
  tone,
  children,
  customizing = false,
  framed = true,
  onMoveUp,
  onMoveDown,
  canMoveUp = false,
  canMoveDown = false,
  onHide,
  span,
  onResizeCommit,
  settingsSpec,
  settingsValues,
  onSetting,
  settingsOpen = false,
  onToggleSettings,
  className = "",
}: {
  title: string;
  icon?: ReactNode;
  tone?: WidgetTone;
  children: ReactNode;
  customizing?: boolean;
  framed?: boolean;
  onMoveUp?: () => void;
  onMoveDown?: () => void;
  canMoveUp?: boolean;
  canMoveDown?: boolean;
  onHide?: () => void;
  /** Current spans, for the keyboard resize steppers. */
  span?: { w: number; h: number };
  onResizeCommit?: (w: number, h: number) => void;
  settingsSpec?: WidgetSettingSpec[];
  settingsValues?: Record<string, number | string>;
  onSetting?: (key: string, value: number | string) => void;
  settingsOpen?: boolean;
  onToggleSettings?: () => void;
  className?: string;
}) {
  const control =
    "flex h-7 w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-ink-800";
  // The gear opens the panel with size steppers (the keyboard path to
  // resizing) and any widget settings.
  const hasPanel = (settingsSpec?.length ?? 0) > 0 || !!onResizeCommit;

  return (
    <Surface
      variant={framed ? "solid" : "glass"}
      className={`${framed ? "" : "border-transparent bg-transparent"} relative flex h-full flex-col overflow-hidden ${className}`}
    >
      <div className={`flex items-center gap-2 px-4 pt-3 ${customizing ? "pb-1" : "pb-0"} ${framed ? "" : "pl-0 pr-0"}`}>
        {/* The grid engine's drag handle: dragging starts from the grip or
            the title only, so swipes and clicks inside the body (the
            carousel!) never start a card drag. */}
        <span
          className={`flex min-w-0 flex-1 items-center gap-2 ${customizing ? "dashboard-drag-handle cursor-grab active:cursor-grabbing" : ""}`}
        >
          {icon && <WidgetIcon tone={tone}>{icon}</WidgetIcon>}
          <h2 className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-200">{title}</h2>
          {customizing && (
            <span aria-hidden="true" title="Drag to reorder" className="flex h-7 w-4 shrink-0 items-center justify-center text-faint">
              <GripVertical size={14} />
            </span>
          )}
        </span>
        {customizing && (
          <div className="flex shrink-0 items-center gap-1">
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
      <div className={`${framed ? "p-4 pt-2" : "pb-1"} min-h-0 flex-1 overflow-y-auto`}>{children}</div>
    </Surface>
  );
}
