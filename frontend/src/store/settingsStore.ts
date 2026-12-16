import { create } from "zustand";
import { persist } from "zustand/middleware";

/**
 * Per-user UI preferences, persisted to localStorage (Calino keeps the same
 * in its settingsStore). These are client-side only — server-wide/admin
 * settings stay in Maintenance.
 */
export type MotionPref = "full" | "reduced" | "off";
export type BackdropPref = "full" | "subtle" | "off";

export interface AccentPreset {
  label: string;
  accent: string;
  violet: string;
  soft: string;
}

export const ACCENT_PRESETS: Record<string, AccentPreset> = {
  azure: { label: "Azure (default)", accent: "#5b8cff", violet: "#8b5cf6", soft: "#3a5bd0" },
  emerald: { label: "Emerald", accent: "#34d399", violet: "#2dd4bf", soft: "#059669" },
  amber: { label: "Amber", accent: "#f0b429", violet: "#f97316", soft: "#b45309" },
  rose: { label: "Rose", accent: "#fb7185", violet: "#e11d48", soft: "#be123c" },
};

interface Settings {
  motion: MotionPref;
  backdrop: BackdropPref;
  ambient: boolean;
  unlockToasts: boolean;
  accent: string; // key of ACCENT_PRESETS
  set: (patch: Partial<Omit<Settings, "set">>) => void;
}

export const useSettings = create<Settings>()(
  persist(
    (set) => ({
      motion: "full",
      backdrop: "full",
      ambient: true,
      unlockToasts: true,
      accent: "azure",
      set: (patch) => set(patch),
    }),
    { name: "achievist.settings" },
  ),
);

/**
 * Applies the effective motion preference as data-motion on <html>:
 * theme.css selects :root[data-motion=...]. "reduced"/"off" set the attribute;
 * "full" defers to the OS, so an OS-level prefers-reduced-motion maps to
 * "reduced" — keeping the OS setting and the in-app setting consistent.
 * With neither, the attribute is removed and no rule matches.
 */
export function applyMotion(pref: MotionPref, osReduced = false) {
  const effective: MotionPref = pref !== "full" ? pref : osReduced ? "reduced" : "full";
  const root = document.documentElement;
  if (effective === "full") root.removeAttribute("data-motion");
  else root.setAttribute("data-motion", effective);
}

/** Applies the accent preset as CSS vars (TW4 utilities reference the vars). */
export function applyAccent(presetKey: string) {
  const preset = ACCENT_PRESETS[presetKey] ?? ACCENT_PRESETS.azure;
  const root = document.documentElement.style;
  root.setProperty("--color-accent", preset.accent);
  root.setProperty("--color-accent-violet", preset.violet);
  root.setProperty("--color-accent-soft", preset.soft);
  // theme.css aliases --ach-accent/--ach-violet to the --color-* vars, so
  // they follow automatically. The glow shadow is derived with relative
  // color syntax so it works for any preset hex.
  root.setProperty(
    "--shadow-glow",
    `0 0 0 1px rgb(from ${preset.accent} r g b / 0.14), 0 12px 32px -12px rgb(from ${preset.accent} r g b / 0.45)`,
  );
}
