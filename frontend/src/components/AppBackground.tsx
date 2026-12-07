import { useEffect, useState } from "react";
import { api, onProfileUpdated } from "../api";
import { useSettings } from "../store/settingsStore";
import { imgUrl } from "../lib/imgUrl";

// Sits behind the whole app at -z-20, below GameDetailPage's own per-game
// backdrop (-z-10) so a game's own art still wins on its detail page.
export function AppBackground() {
  const [url, setUrl] = useState<string | null>(null);
  const ambient = useSettings((s) => s.ambient);

  useEffect(() => {
    api.profile()
      .then((p) => setUrl(p.background_url))
      .catch(() => setUrl(null));
    return onProfileUpdated((p) => setUrl(p.background_url));
  }, []);

  // No custom background set: paint the default ambient layer (accent halo +
  // faint grid from theme.css) rather than nothing, so the app still has
  // depth and the translucent cards have something to sit on.
  if (!url) return ambient ? <div className="ambient-layer fixed inset-0 -z-20" aria-hidden /> : null;

  return (
    <>
      <div
        className="fixed inset-0 -z-20 bg-cover bg-center opacity-40"
        style={{ backgroundImage: `url("${imgUrl(url).replace(/"/g, '\\"')}")` }}
      />
      <div className="fixed inset-0 -z-20 bg-gradient-to-b from-ink-950/60 via-ink-950/80 to-ink-950" />
    </>
  );
}
