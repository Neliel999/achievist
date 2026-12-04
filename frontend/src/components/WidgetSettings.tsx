import type { WidgetSettingSpec } from "../widgets/types";

/**
 * The per-widget settings row shown under a card's title in customize mode.
 *
 * The controls are described by the widget's `settings` spec in the registry,
 * so adding a setting to a widget is one entry there — this component just
 * renders number steppers and selects. Values are already clamped by the
 * spec on change, and the server clamps again on save.
 */
export function WidgetSettings({
  specs,
  values,
  onChange,
}: {
  specs: WidgetSettingSpec[];
  values: Record<string, number | string>;
  onChange: (key: string, value: number | string) => void;
}) {
  if (specs.length === 0) return null;
  return (
    <div
      className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 pb-2"
      role="group"
      aria-label="Widget settings"
    >
      {specs.map((s) => (
        <label key={s.key} className="flex items-center gap-1.5 text-xs text-muted">
          <span>{s.label}</span>
          {s.kind === "number" ? (
            <input
              type="number"
              min={s.min}
              max={s.max}
              step={1}
              value={values[s.key] ?? s.default}
              onChange={(e) => {
                const v = Number(e.target.value);
                if (Number.isInteger(v)) onChange(s.key, Math.min(Math.max(v, s.min), s.max));
              }}
              aria-label={s.label}
              title={s.hint}
              className="h-7 w-20 rounded-md border border-line/70 bg-ink-800 px-1.5 text-xs tabular-nums text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/70"
            />
          ) : (
            <select
              value={values[s.key] ?? s.default}
              onChange={(e) => onChange(s.key, e.target.value)}
              aria-label={s.label}
              className="h-7 rounded-md border border-line/70 bg-ink-800 px-1 text-xs text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/70"
            >
              {s.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          )}
        </label>
      ))}
    </div>
  );
}
