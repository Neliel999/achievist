import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";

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
};

/** Backwards-compatible alias for the primary skin. Prefer <Button>. */
export const primaryButtonClass = BUTTON_SKINS.primary;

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
 * Card wrapper. `glass` is the translucent variant the summary bar uses over
 * the ambient backdrop; `hover` adds the lift + glow used by clickable cards
 * (`hover-lift` is what the reduced-motion block in theme.css pins back).
 */
const SURFACE_SKINS: Record<string, string> = {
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
  /** "button" for clickable cards — keeps native button semantics/a11y. */
  as?: "div" | "button";
} & HTMLAttributes<HTMLElement>) {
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
