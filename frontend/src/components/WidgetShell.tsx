import type { ReactNode } from "react";
import { ChevronDown, ChevronUp, GripVertical, X } from "lucide-react";
import { Surface } from "./ui";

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
}) {
  const control =
    "flex h-7 w-7 items-center justify-center rounded-md border border-line/70 bg-ink-800 text-muted transition hover:bg-ink-700 hover:text-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-ink-800";

  return (
    <Surface
      variant={framed ? "solid" : "glass"}
      className={`${framed ? "" : "border-transparent bg-transparent"} ${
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
      <div className={framed ? "p-4 pt-2" : "pb-1"}>{children}</div>
    </Surface>
  );
}
