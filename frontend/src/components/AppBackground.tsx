import { useSettings } from "../store/settingsStore";
import { useProxiedBgUrl } from "../lib/imgUrl";
import { useProfile } from "../hooks/useSummary";

// Sits behind the whole app at -z-20, below GameDetailPage's own per-game
// backdrop (-z-10) so a game's own art still wins on its detail page.
export function AppBackground() {
  const ambient = useSettings((s) => s.ambient);
  const { data: profile } = useProfile();
  const url = profile?.background_url ?? null;
  // CSS backgrounds have no onError, so probe the proxied URL with a JS
  // Image() first and fall back to the direct URL if the proxy 502s (e.g. an
  // oversized hero set as background — the browser loads it without the
  // server-side size cap).
  const bg = useProxiedBgUrl(url);

  // No custom background set: paint the default ambient layer (accent halo +
  // faint grid from theme.css) rather than nothing, so the app still has
  // depth and the translucent cards have something to sit on.
  if (!url) return ambient ? <div className="ambient-layer fixed inset-0 -z-20" aria-hidden /> : null;

  return (
    <>
      <div
        className="fixed inset-0 -z-20 bg-cover bg-center opacity-40"
        style={{ backgroundImage: `url("${(bg ?? url).replace(/"/g, '\\"')}")` }}
      />
      <div className="fixed inset-0 -z-20 bg-gradient-to-b from-ink-950/60 via-ink-950/80 to-ink-950" />
    </>
  );
}
