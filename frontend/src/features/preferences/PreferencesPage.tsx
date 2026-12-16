import { Monitor, Image, Sparkles, Bell, Palette } from "lucide-react";
import { SectionHeading, Surface, Tag } from "../../components/ui";
import { ACCENT_PRESETS, useSettings, type BackdropPref, type MotionPref } from "../../store/settingsStore";

/**
 * Per-user UI preferences (client-side, persisted to localStorage via
 * settingsStore). Server-wide/admin operations stay in Maintenance.
 */

const MOTION_OPTIONS: { value: MotionPref; label: string; hint: string }[] = [
  { value: "full", label: "Full", hint: "Follows your OS setting" },
  { value: "reduced", label: "Reduced", hint: "Minimal motion regardless of OS" },
  { value: "off", label: "Off", hint: "No transitions at all" },
];

const BACKDROP_OPTIONS: { value: BackdropPref; label: string; hint: string }[] = [
  { value: "full", label: "Full", hint: "Game art at full strength" },
  { value: "subtle", label: "Subtle", hint: "Dimmed art" },
  { value: "off", label: "Off", hint: "No game backdrop" },
];

function Row({
  icon,
  label,
  hint,
  children,
}: {
  icon: React.ReactNode;
  label: string;
  hint: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 text-faint">{icon}</span>
        <div>
          <div className="text-sm font-medium text-slate-200">{label}</div>
          <div className="text-xs text-faint">{hint}</div>
        </div>
      </div>
      <div className="flex items-center gap-2 sm:justify-end">{children}</div>
    </div>
  );
}

function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div className="inline-flex rounded-lg border border-line bg-ink-900/60 p-0.5" role="group">
      {options.map((o) => (
        <button
          key={o.value}
          onClick={() => onChange(o.value)}
          aria-pressed={value === o.value}
          className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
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

function Toggle({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
}) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 flex-shrink-0 rounded-full transition ${checked ? "bg-accent" : "bg-ink-600"}`}
    >
      <span
        className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? "left-[22px]" : "left-0.5"}`}
      />
    </button>
  );
}

export function PreferencesPage() {
  const { motion, backdrop, ambient, unlockToasts, accent, set } = useSettings();

  return (
    <div className="space-y-6">
      <div>
        <SectionHeading as="h1" size="lg" gradient icon={<Sparkles size={20} />}>
          Preferences
        </SectionHeading>
        <p className="mt-1 text-sm text-muted">
          Per-user UI settings, saved in this browser. Install-wide operations live in Maintenance.
        </p>
      </div>

      <Surface>
        <div className="divide-y divide-line/60">
          <Row icon={<Monitor size={16} />} label="Motion" hint="Page transitions and animations">
            <Segmented
              options={MOTION_OPTIONS}
              value={motion}
              onChange={(v) => set({ motion: v })}
            />
          </Row>
          <Row icon={<Image size={16} />} label="Game backdrop" hint="Full-page art on game pages">
            <Segmented
              options={BACKDROP_OPTIONS}
              value={backdrop}
              onChange={(v) => set({ backdrop: v })}
            />
          </Row>
          <Row icon={<Sparkles size={16} />} label="Ambient glow" hint="The breathing halo behind the app">
            <Toggle checked={ambient} onChange={(v) => set({ ambient: v })} label="Ambient glow" />
          </Row>
          <Row icon={<Bell size={16} />} label="Unlock toasts" hint="Popups when achievements are unlocked">
            <Toggle checked={unlockToasts} onChange={(v) => set({ unlockToasts: v })} label="Unlock toasts" />
          </Row>
        </div>
      </Surface>

      <Surface className="p-4">
        <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
          <Palette size={16} className="text-faint" /> Accent color
        </div>
        <div className="flex flex-wrap gap-2">
          {Object.entries(ACCENT_PRESETS).map(([key, p]) => (
            <button
              key={key}
              onClick={() => set({ accent: key })}
              aria-pressed={accent === key}
              className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                accent === key ? "border-accent/50 bg-accent/10 text-slate-200" : "border-line text-muted hover:text-slate-200"
              }`}
            >
              <span
                className="h-3.5 w-3.5 rounded-full"
                style={{ background: `linear-gradient(135deg, ${p.accent}, ${p.violet})` }}
              />
              {p.label}
              {accent === key && <Tag size="xs" className="bg-accent/20 text-accent">active</Tag>}
            </button>
          ))}
        </div>
      </Surface>
    </div>
  );
}
