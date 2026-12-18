import { useId } from "react";
import type { ButtonHTMLAttributes, ElementType, HTMLAttributes, ReactNode } from "react";

/**
 * Shared visual primitives.
 *
 * Every card, pill, button and progress bar in the app had grown its own copy
 * of the same handful of Tailwind classes, which is how the surfaces drifted
 * apart (three different card paddings, two different pill radii). These are
 * the pieces the UI-refresh passes touch, so they live in one place now.
 *
 * Pure Tailwind + the tokens in index.css (@theme, Tailwind 4) — no imports
 * beyond React.
 */

/**
 * Button skins. `primary` is the accent-to-violet gradient CTA with the
 * shared glow. Exported as a map (not a bare string) so new variants slot in
 * next to it; prefer the <Button> component, which wraps this map.
 */
export const BUTTON_SKINS: Record<string, string> = {
  primary:
    "inline-flex items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-accent to-accent-violet px-4 py-2 text-sm font-semibold text-white shadow-glow transition hover:from-accent/90 hover:to-accent-violet/90 disabled:opacity-60",
  // secondary actions (Store link, Change Art, toolbar buttons): a quiet
  // bordered chip with the same tokens as the toolbar inputs, lifting on hover
  ghost:
    "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-1.5 text-xs font-medium text-muted backdrop-blur-sm transition hover:border-accent/30 hover:text-slate-200 disabled:opacity-50",
};

/**
 * The button. Callers append only their own layout utilities
 * (`w-full sm:w-auto`, `shrink-0`, …) via className.
 */
export function Button({
  children,
  className = "",
  variant = "primary",
  ...rest
}: {
  children: ReactNode;
  className?: string;
  variant?: keyof typeof BUTTON_SKINS;
} & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button className={`${BUTTON_SKINS[variant]} ${className}`} {...rest}>
      {children}
    </button>
  );
}

/**
 * A labeled group of mutually exclusive toggle buttons (sort order, view
 * mode, motion preference). `label` is required so the group always has an
 * accessible name, and every button exposes its state via `aria-pressed`
 * rather than leaving screen readers to infer it from the styling.
 */
export function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
  className = "",
}: {
  options: { value: T; label: ReactNode }[];
  value: T;
  onChange: (v: T) => void;
  /** Accessible name for the group. Required — an anonymous group is a bug. */
  label: string;
  className?: string;
}) {
  return (
    <div
      className={`inline-flex rounded-lg border border-line bg-ink-900/60 p-0.5 ${className}`}
      role="group"
      aria-label={label}
    >
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          aria-pressed={value === o.value}
          className={`flex-shrink-0 whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium transition ${
            value === o.value
              ? "bg-gradient-to-r from-accent/25 to-accent-violet/25 text-accent"
              : "text-muted hover:text-slate-200"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/**
 * Card wrapper. `glass` is the translucent variant the summary bar uses over
 * the ambient backdrop; `hover` adds the lift + glow used by clickable cards
 * (`hover-lift` is what the reduced-motion block in theme.css pins back).
 */
// Exported like BUTTON_SKINS so the variant map is iterable from tests, which
// lock every entry's class output.
export const SURFACE_SKINS: Record<string, string> = {
  solid: "border-line bg-ink-850",
  glass: "border-line/50 bg-ink-850/45 backdrop-blur-md",
  // decorative stack layer behind a deck card
  raised: "border-line bg-ink-800",
  // accent-tinted banner / highlight
  accent: "border-accent/30 bg-accent/10",
  "accent-strong": "border-accent/60 bg-ink-850 ring-1 ring-accent/25",
};

export function Surface({
  children,
  className = "",
  variant = "solid",
  hover = false,
  as = "div",
  ...rest
}: {
  children?: ReactNode;
  className?: string;
  variant?: keyof typeof SURFACE_SKINS;
  hover?: boolean;
  /** "button" for clickable cards, a router Link for navigable ones. */
  as?: ElementType;
} & HTMLAttributes<HTMLElement> & Record<string, unknown>) {
  const Comp = as;
  return (
    <Comp
      className={`rounded-card border ${SURFACE_SKINS[variant]} ${
        // hover-lift is self-contained in theme.css (transform + transition);
        // only the color hovers stay here.
        hover ? "hover-lift hover:border-accent/30 hover:shadow-glow" : ""
      } ${className}`}
      {...rest}
    >
      {children}
    </Comp>
  );
}

/**
 * The completion bar. Sizing (height, width, flex) comes from `className` so
 * the same fill can sit in a card, a row or a milestone panel. It carries the
 * progressbar role itself so callers can't forget the aria wiring; `title` is
 * for the extra context a bare percentage can't express (e.g. the raw
 * achieved/unlocked counts behind a deck's merged figure).
 */
export function ProgressBar({
  pct,
  className = "",
  label = "Progress",
  title,
}: {
  pct: number;
  className?: string;
  label?: string;
  title?: string;
}) {
  const clamped = Math.max(0, Math.min(100, pct));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={clamped}
      title={title}
      className={`overflow-hidden rounded-full bg-ink-900/80 ${className}`}
    >
      <div
        className="h-full rounded-full bg-gradient-to-r from-accent-soft via-accent to-accent-violet"
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

/**
 * Circular progress. The ring exists because a percentage read as a number
 * says nothing about how far along it is once it sits next to five other
 * numbers — drawn as an arc it is legible at a glance.
 *
 * Inline SVG on purpose: one arc needs no layout pass, and pulling a chart
 * library in for a 56px gauge would cost more than the whole primitive. The
 * stroke is the accent -> violet gradient the buttons and the progress bar
 * already travel along; the track is ink-700 so an empty ring still reads as a
 * ring rather than as a missing widget.
 *
 * `label` is what goes in the middle (usually the percentage, sometimes the
 * milestone count), so callers can style the number themselves via
 * `labelClassName` without reaching into the SVG.
 */
export function ProgressRing({
  pct,
  size = 56,
  stroke = 5,
  label,
  labelClassName = "text-xs font-bold",
  className = "",
}: {
  pct: number;
  /** Outer diameter in px — the SVG is sized exactly, no viewBox scaling. */
  size?: number;
  stroke?: number;
  label?: ReactNode;
  labelClassName?: string;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, pct));
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  // One gradient per instance: <defs> ids are document-global, and two rings
  // on the same page must not end up sharing (or clobbering) each other's.
  const gradientId = `ring-${useId().replace(/:/g, "")}`;
  return (
    <div
      className={`relative inline-flex shrink-0 items-center justify-center ${className}`}
      style={{ width: size, height: size }}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        aria-hidden="true"
        className="-rotate-90"
      >
        <defs>
          <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" style={{ stopColor: "var(--color-accent)" }} />
            <stop offset="100%" style={{ stopColor: "var(--color-accent-violet)" }} />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={stroke}
          className="stroke-ink-700"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - clamped / 100)}
          className="transition-[stroke-dashoffset] duration-500"
        />
      </svg>
      {label != null && (
        <span
          className={`absolute inset-0 flex items-center justify-center tabular-nums text-slate-100 ${labelClassName}`}
        >
          {label}
        </span>
      )}
    </div>
  );
}

/**
 * The per-stat gradient behind a StatTile's icon chip: playtime is the brand
 * blue, completion the "good" green, time-to-beat the "warn" amber. Keeping
 * the three here is what stops a caller from inventing a fourth meaning for
 * one of the colours.
 */
const STAT_TONES = {
  accent: "bg-gradient-to-br from-accent to-accent-violet text-white",
  good: "bg-gradient-to-br from-good to-emerald-600 text-ink-950",
  warn: "bg-gradient-to-br from-warn to-amber-600 text-ink-950",
} as const;

/**
 * One hero stat: a 40px gradient icon chip, the value at display size and a
 * small caps label, on the same glass surface the rest of the app uses.
 * `ringPct` swaps in a ProgressRing on the right (with the percentage in its
 * centre) for the one stat that is itself a percentage. Value and label both
 * truncate: on a phone the tile is ~160px wide, so a long label ellipsizes
 * instead of wrapping under the value or getting clipped by the ring.
 */
export function StatTile({
  label,
  value,
  icon,
  tone = "accent",
  ringPct,
  ringSize = 56,
  className = "",
}: {
  label: string;
  value: ReactNode;
  icon: ReactNode;
  tone?: keyof typeof STAT_TONES;
  /** Draws a completion ring instead of relying on the value alone. */
  ringPct?: number;
  ringSize?: number;
  className?: string;
}) {
  return (
    <Surface variant="glass" className={`flex items-center gap-3 p-3 ${className}`}>
      <span
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ring-1 ring-white/10 ${STAT_TONES[tone]}`}
      >
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-2xl font-bold leading-tight tabular-nums text-slate-100">
          {value}
        </div>
        <div className="truncate text-[10px] uppercase tracking-wide text-faint" title={label}>
          {label}
        </div>
      </div>
      {ringPct != null && (
        <ProgressRing pct={ringPct} size={ringSize} label={`${Math.round(ringPct)}%`} />
      )}
    </Surface>
  );
}

/**
 * Small status chip (Mastered / Finished, platform counts). Colours stay at
 * the call site — this only fixes the shape. `xs` is the badge size, `sm` the
 * inline meta size.
 */
export function Tag({
  children,
  className = "",
  size = "sm",
  title,
}: {
  children: ReactNode;
  className?: string;
  size?: "xs" | "sm";
  title?: string;
}) {
  const scale = size === "xs" ? "px-2 py-0.5 text-[10px] font-semibold" : "px-2 py-0.5 text-[11px]";
  return (
    <span title={title} className={`inline-flex items-center rounded-md ${scale} ${className}`}>
      {children}
    </span>
  );
}

/**
 * A rarity breakdown as one stacked bar: a segment per tier, sized by its
 * share of the game's achievements, plus a legend row underneath.
 *
 * The colour and text-class per tier are passed in rather than imported so
 * this stays a layout primitive — the tier palette lives in lib/rarity.ts and
 * is also consumed by the Statistics charts. Counts only go inside a segment
 * that is wide enough to hold them (`minLabelPct`); every count is in the
 * legend either way, so nothing is lost on a game whose tiers are lopsided.
 */
export function RarityBar({
  segments,
  minLabelPct = 9,
  className = "",
}: {
  /** In display order (rarest first); `color` is a hex, `textClass` a Tailwind text colour. */
  segments: { label: string; count: number; color: string; textClass?: string }[];
  /** Segments narrower than this (in %) drop their inner count. */
  minLabelPct?: number;
  className?: string;
}) {
  const total = segments.reduce((sum, s) => sum + s.count, 0);
  if (total <= 0) return null;
  const summary = segments.map((s) => `${s.label}: ${s.count}`).join(", ");
  return (
    <div className={className}>
      <div
        role="img"
        aria-label={`Rarity breakdown — ${summary}`}
        className="flex h-3.5 w-full overflow-hidden rounded-full bg-ink-900/80"
      >
        {segments.map((s) => {
          const share = (s.count / total) * 100;
          return (
            <div
              key={s.label}
              title={`${s.label}: ${s.count}`}
              style={{ width: `${share}%`, backgroundColor: s.color }}
              className="flex h-full items-center justify-center overflow-hidden"
            >
              {share >= minLabelPct && (
                <span className="text-[10px] font-semibold text-ink-950">{s.count}</span>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px]">
        {segments.map((s) => (
          <span key={s.label} className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: s.color }} />
            <span className={s.textClass ?? "text-muted"}>{s.label}</span>
            <span className="tabular-nums text-faint">{s.count}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

/**
 * Panel/page heading. `gradient` + `size="lg"` is the page hero (`as="h1"`),
 * where the wordmark's accent-to-violet travel is echoed.
 */
export function SectionHeading({
  children,
  hint,
  icon,
  className = "",
  gradient = false,
  size = "sm",
  as: Heading = "h2",
}: {
  children: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  className?: string;
  gradient?: boolean;
  size?: "sm" | "lg";
  as?: "h1" | "h2" | "h3";
}) {
  const scale = size === "lg" ? "text-2xl font-bold tracking-tight" : "text-sm font-semibold";
  return (
    <Heading className={`flex items-center gap-2 text-slate-200 ${scale} ${className}`}>
      {icon && <span className="text-faint">{icon}</span>}
      <span
        className={
          gradient
            ? "bg-gradient-to-r from-slate-100 via-accent to-accent-violet bg-clip-text text-transparent"
            : ""
        }
      >
        {children}
      </span>
      {hint && <span className="font-normal text-faint">{hint}</span>}
    </Heading>
  );
}
