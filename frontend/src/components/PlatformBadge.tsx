import { PLATFORM_META, PSN_CONSOLE_CHIP, platformLabel, psnConsoleLabel } from "../lib/platforms";
import { usePlatformIcons } from "../lib/platformIcons";

// Neutral chrome for badges that carry an override icon: the per-platform
// badge color can clash with the game card behind it, and with the icon
// itself, so icon badges sit on a neutral dark chip (light glyphs read well
// on it).
const ICON_BADGE = "inline-flex items-center rounded-md border border-ink-600 bg-ink-800/90 p-1";

export function PlatformBadge({ platform, console }: { platform: string; console?: string | null }) {
  const meta = PLATFORM_META[platform];
  const cls = meta?.badge ?? "bg-ink-700 text-slate-300 border-ink-600";
  // Operator-supplied icon override for this platform, if any (rendered via
  // <img> so SVG scripts can't execute); otherwise the stock colored dot.
  const icons = usePlatformIcons();
  const iconUrl = icons[platform];
  const label = platformLabel(platform);
  // A console tag stands alone ("PS5", not "PlayStation · PS5"), styled like
  // the PS5 system's trophy-tab tags; a multi-console game gets one chip per
  // console ("PS5", "PS4").
  const consoles = console ? console.split(",").map((t) => t.trim()).filter(Boolean) : [];
  // Console-scoped overrides live under "<platform>-<CONSOLE>" manifest keys
  // (psn-PS5). When the manifest carries any for this platform, console
  // chips render as icons and consoles WITHOUT an icon (e.g. PC when the
  // operator supplied no psn-PSPC.svg) are dropped from the display only —
  // data and filters are untouched.
  const consoleIconMode = Object.keys(icons).some((k) => k.startsWith(`${platform}-`));
  const iconChips = consoles.flatMap((token) => {
    const url = icons[`${platform}-${token}`];
    return url ? [{ token, url }] : [];
  });
  if (consoles.length > 0 && !consoleIconMode) {
    return (
      <>
        {consoles.map((token) => (
          <span
            key={token}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold ${PSN_CONSOLE_CHIP[token] ?? cls}`}
          >
            {psnConsoleLabel(token)}
          </span>
        ))}
      </>
    );
  }
  if (iconChips.length > 0) {
    // Icon chips; if no console chip had an icon (e.g. a PC-only PSN game),
    // fall through to the platform badge below.
    return (
      <>
        {iconChips.map(({ token, url }) => (
          <span key={token} title={psnConsoleLabel(token)} className={ICON_BADGE}>
            <img
              src={url}
              alt={psnConsoleLabel(token)}
              // w-auto: the chip follows the SVG's own aspect ratio, so the
              // wide wordmark tiles (psn-PS*) render as wide pills, not squares
              className="h-[20px] w-auto flex-shrink-0 rounded-[3px] object-contain"
            />
          </span>
        ))}
      </>
    );
  }
  // With an override icon the badge is icon-only (the label stays available
  // as alt/title); without one it keeps the stock dot + label.
  if (iconUrl) {
    return (
      <span title={label} className={ICON_BADGE}>
        <img src={iconUrl} alt={label} className="h-[24px] w-[24px] flex-shrink-0 rounded-[3px] object-contain" />
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold ${cls}`}
    >
      <span
        className="h-1.5 w-1.5 flex-shrink-0 rounded-full"
        style={{ background: meta?.dot ?? "#9ca3af" }}
      />
      {label}
    </span>
  );
}
