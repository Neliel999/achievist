import { useEffect, useState } from "react";
import type { Variants } from "motion/react";
import { useSettings } from "../store/settingsStore";

/**
 * The app's motion vocabulary (Calino keeps the same in lib/motion.ts):
 * durations in seconds (motion's unit), eases as cubic-bezier arrays.
 * Everything animated in the app goes through these so a "snappier" tweak
 * is a one-line change. prefers-reduced-motion is honored per call site via
 * the *Transition(reducedMotion) helpers.
 */
export const DUR = { fast: 0.15, base: 0.2, slow: 0.3 } as const;

export const EASE_OUT: [number, number, number, number] = [0.33, 1, 0.68, 1];

/**
 * Snappy spring for card-like entrances/exits (deck fan members): settles in
 * roughly 350 ms. Call sites pair it with a stagger delay and must override
 * it with { duration: 0 } under useMotionReduced().
 */
export const SPRING_CARD = { type: "spring", stiffness: 300, damping: 25 } as const;

/** Per-item stagger (seconds) for fan-outs; overlaps each spring's settle. */
export const STAGGER = 0.04;

/** Page pane: slides up 8px while fading in, exits upward. Used on <main>. */
export const PAGE_ENTER: Variants = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -8 },
};

/** Plain cross-fade for shell-level layers (game backdrop). */
export const FADE: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1 },
  exit: { opacity: 0 },
};

/** One-shot entrance for content that mounts in place (no exit). */
export const FADE_UP: Variants = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
};

// The *Transition helpers accept boolean | null so callers can pass a
// not-yet-read media query through; useSystemReduced() always has a boolean.
export const pageTransition = (reducedMotion: boolean | null) => ({
  duration: reducedMotion ? 0 : DUR.base,
  ease: EASE_OUT,
});

export const backdropTransition = (reducedMotion: boolean | null) => ({
  duration: reducedMotion ? 0 : DUR.slow,
  ease: EASE_OUT,
});

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

/**
 * The OS-level prefers-reduced-motion setting, kept live. motion's own
 * useReducedMotion() snapshots the media query once at mount and never
 * re-reads it, so an OS-level change mid-session would go unnoticed — this
 * subscribes to the query's change events instead.
 */
export function useSystemReduced(): boolean {
  const [reduced, setReduced] = useState(() => window.matchMedia(REDUCED_MOTION_QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(REDUCED_MOTION_QUERY);
    const onChange = () => setReduced(mq.matches);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

/**
 * Effective reduced-motion: the user's Preferences setting wins over the OS
 * media query ("reduced"/"off" force it on, "full" defers to the OS).
 */
export function useMotionReduced(): boolean {
  const pref = useSettings((s) => s.motion);
  const sysReduced = useSystemReduced();
  if (pref !== "full") return true;
  return sysReduced;
}

export function usePageTransition() {
  return pageTransition(useMotionReduced());
}

export function useBackdropTransition() {
  return backdropTransition(useMotionReduced());
}
