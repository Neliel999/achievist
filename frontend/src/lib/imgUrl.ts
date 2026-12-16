import { useEffect, useState, type SyntheticEvent } from "react";

// Rewrites known third-party CDN image URLs to the same-origin proxy
// (GET /api/img?url=…), so covers/icons render even on clients whose network
// cannot reach those hosts directly (issue #15). Mirrors
// DEFAULT_ALLOWED_HOSTS in app/imgproxy.py — keep the two in sync. To proxy
// a custom host (e.g. a self-hosted Nextcloud), add it here AND to
// IMG_PROXY_EXTRA_HOSTS on the backend; anything not listed here is fetched
// directly by the browser, exactly as before.
//
// PSN is special: m.np.playstation.com only serves JSON. The image URLs in
// its payloads (trophyIconUrl, trophyTitleIconUrl, legacy trophy icons) live
// on separate PSN CDNs that the psn sync stores verbatim, hence these payload
// image hosts — not API hosts:
//   image.api.playstation.com    trophyIconUrl
//   dl.playstation.net           trophyTitleIconUrl (psnobj.prod.dl. / nsx.np.dl.)
//   np.community.playstation.net legacy trophy icons (trophyNN.np.community.)
const KNOWN_HOSTS = [
  "cdn2.steamgriddb.com",
  "cdn.steamgriddb.com",
  "steamgriddb.com",
  "media.steampowered.com",
  "steamstatic.com",
  "steamcdn-a.akamaihd.net",
  "m.exophase.com",
  "images.igdb.com",
  "retroachievements.org",
  "image-ssl.xboxlive.com",
  // Xbox payload image hosts (see the PSN note above): titlehub images[].url /
  // displayImage and achievement mediaAssets URLs stored verbatim by the xbox
  // sync live on the EDS image CDN, not the API hosts.
  "images-eds-ssl.xboxlive.com",
  "images-eds.xboxlive.com",
  // Epic keyImages + achievement unlocked/lockedIconLink (epic sync).
  "cdn1.epicgames.com",
  "cdn2.epicgames.com",
  // GOG boxart/background from gogdb.org product.json (gog sync).
  "images.gog-statics.com",
  "thumbnails.roblox.com",
  "render.guildwars2.com",
  "wgcdn.co",
  "wargaming.net",
  "m.np.playstation.com",
  // PSN payload image hosts (see the comment above): not API hosts.
  "image.api.playstation.com",
  "dl.playstation.net",
  "np.community.playstation.net",
];

export function imgUrl(u: string): string;
export function imgUrl(u: string | null | undefined): string | null;
export function imgUrl(u: string | null | undefined): string | null {
  if (!u) return null;
  try {
    const p = new URL(u);
    if (
      (p.protocol === "http:" || p.protocol === "https:") &&
      KNOWN_HOSTS.some((h) => p.hostname === h || p.hostname.endsWith("." + h))
    ) {
      return `/api/img?url=${encodeURIComponent(u)}`;
    }
  } catch {
    // not an absolute URL — a relative path, used as-is
  }
  return u;
}

const PROXY_PREFIX = "/api/img?url=";

/**
 * Inverse of imgUrl(): the direct upstream URL behind a proxied src
 * ("/api/img?url=…" → the decoded url param), or the input unchanged.
 */
export function directUrl(src: string): string {
  if (!src.startsWith(PROXY_PREFIX)) return src;
  try {
    return decodeURIComponent(src.slice(PROXY_PREFIX.length));
  } catch {
    return src;
  }
}

/**
 * onError handler for <img> sites fed by imgUrl(): when the same-origin proxy
 * fails (e.g. the upstream body is over IMG_PROXY_MAX_IMAGE_MB and 502s, or
 * the CDN is blocked for the server too), swap to the direct URL once — the
 * browser has no server-side size cap, so an oversized hero PNG still renders
 * on clients that CAN reach the CDN. Loop-safe: directUrl(direct) === direct,
 * so a failing direct load is a no-op.
 */
export function imgUrlFallback(e: SyntheticEvent<HTMLImageElement>): void {
  const img = e.currentTarget;
  // getAttribute, not .src: the property returns the resolved absolute URL,
  // the prefix check needs the literal attribute value we rendered.
  const raw = img.getAttribute("src") ?? "";
  const direct = directUrl(raw);
  if (direct !== raw) img.src = direct;
}

/**
 * For CSS background-image sites (which have no onError): probe the proxied
 * URL with a JS Image() first; if the proxy errors, resolve to the direct URL
 * for clients that can reach the CDN. Returns the URL to paint, or null.
 */
export function useProxiedBgUrl(u: string | null | undefined): string | null {
  const proxied = imgUrl(u);
  const [resolved, setResolved] = useState<string | null>(proxied);
  useEffect(() => {
    setResolved(proxied);
    if (!proxied || !proxied.startsWith(PROXY_PREFIX)) return;
    let cancelled = false;
    const img = new Image();
    img.onload = () => {
      if (!cancelled) setResolved(proxied);
    };
    img.onerror = () => {
      if (!cancelled) setResolved(directUrl(proxied));
    };
    img.src = proxied;
    return () => {
      cancelled = true;
    };
  }, [proxied]);
  return resolved;
}
