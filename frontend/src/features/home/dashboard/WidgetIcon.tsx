import type { ReactNode } from "react";
import type { WidgetTone } from "./types";

/**
 * The per-widget gradient chip behind a widget's icon — the StatTile pattern
 * shrunk to title-bar size, with the palette extended past the stat tones
 * (rose and cyan included) so each dashboard panel gets its own hue in the
 * shell's title bar and in the picker.
 */
export const WIDGET_TONES: Record<WidgetTone, string> = {
  accent: "bg-gradient-to-br from-accent to-accent-violet text-white",
  violet: "bg-gradient-to-br from-violet-500 to-fuchsia-600 text-white",
  rose: "bg-gradient-to-br from-rose-500 to-pink-600 text-white",
  cyan: "bg-gradient-to-br from-cyan-400 to-sky-600 text-ink-950",
  amber: "bg-gradient-to-br from-warn to-amber-600 text-ink-950",
  green: "bg-gradient-to-br from-good to-emerald-600 text-ink-950",
};

export function WidgetIcon({ tone = "accent", children }: { tone?: WidgetTone; children: ReactNode }) {
  return (
    <span
      aria-hidden="true"
      className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg ring-1 ring-white/10 ${WIDGET_TONES[tone]}`}
    >
      {children}
    </span>
  );
}
