import { LayoutGrid, RotateCcw } from "lucide-react";
import { SectionHeading, Surface } from "./ui";
import { WIDGETS } from "../widgets/registry";
import type { WidgetId } from "../widgets/types";

/**
 * The add/remove half of customize mode: a checkbox per widget the app knows
 * about, in registry order.
 *
 * Checkboxes rather than drag-from-a-tray because the list of widgets is
 * short and the state is two-valued (on the dashboard or not) — and because
 * a checkbox is the one control every input method already agrees on. Moving
 * what's on the dashboard happens on the cards themselves.
 */
export function WidgetPicker({
  visibleIds,
  onToggle,
  onReset,
}: {
  visibleIds: WidgetId[];
  onToggle: (id: WidgetId, visible: boolean) => void;
  onReset: () => void;
}) {
  return (
    <Surface className="p-4" role="group" aria-label="Customize Home">
      <div className="flex items-center justify-between gap-2">
        <SectionHeading icon={<LayoutGrid size={14} />}>Widgets</SectionHeading>
        <button
          type="button"
          onClick={onReset}
          className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-muted transition hover:bg-ink-800 hover:text-slate-200"
        >
          <RotateCcw size={12} />
          Reset to default
        </button>
      </div>
      <p className="mt-1 text-xs text-muted">
        Tick what belongs on your dashboard. Drag a card, or use its arrows, to move it.
      </p>
      <ul className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
        {WIDGETS.map((w) => {
          const checked = visibleIds.includes(w.id);
          return (
            <li key={w.id}>
              <label
                className={`flex cursor-pointer items-start gap-2 rounded-lg border px-2.5 py-2 transition ${
                  checked
                    ? "border-accent/40 bg-accent/10"
                    : "border-line/70 bg-ink-800/40 hover:bg-ink-800"
                }`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(e) => onToggle(w.id, e.target.checked)}
                  className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-accent"
                />
                <span className="min-w-0">
                  <span className="flex items-center gap-1.5 text-[13px] font-medium text-slate-100">
                    <span className="text-faint">{w.icon}</span>
                    {w.title}
                  </span>
                  <span className="mt-0.5 block text-[11px] leading-snug text-muted">
                    {w.description}
                  </span>
                </span>
              </label>
            </li>
          );
        })}
      </ul>
    </Surface>
  );
}
