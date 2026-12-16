import { useEffect, useState } from "react";
import { api } from "../api";

// Manifest of operator-supplied platform icon overrides (PLATFORM_ICONS_DIR
// on the server, see app/platform_icons.py). Fetched once per page load and
// shared by every PlatformBadge; any failure resolves to {} so the badges
// fall back to the stock dot + label rendering.
let manifestPromise: Promise<Record<string, string>> | null = null;

export function platformIconUrls(): Promise<Record<string, string>> {
  if (!manifestPromise) {
    // Promise.resolve().then(...) so even a synchronously throwing call
    // (e.g. a test's partial api mock) lands in the catch below.
    manifestPromise = Promise.resolve()
      .then(() => api.platformIcons())
      .then((m) => m.icons ?? {})
      .catch(() => ({}));
  }
  return manifestPromise;
}

export function usePlatformIcons(): Record<string, string> {
  const [icons, setIcons] = useState<Record<string, string>>({});
  useEffect(() => {
    let active = true;
    platformIconUrls().then((m) => {
      if (active) setIcons(m);
    });
    return () => {
      active = false;
    };
  }, []);
  return icons;
}
