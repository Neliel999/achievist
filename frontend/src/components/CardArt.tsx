import { motion } from "motion/react";
import type { ReactNode } from "react";
import { imgUrl, imgUrlFallback, useProxiedBgUrl } from "../lib/imgUrl";

const ART_IMG_CLASS =
  "pointer-events-none absolute inset-0 h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]";

/**
 * Full-bleed card background shared by GameCard and the series cards.
 * Both URLs are raw upstream URLs — they are proxied here (see lib/imgUrl).
 * `wide` is genuine landscape art (SGDB heroes/grids, close to the card's
 * aspect ratio) and fills the card sharp with a left gradient carrying the
 * text; `fallback` is portrait/square art (IGDB box art, icons) — blurred into
 * a soft ambient backdrop instead of hard-cropping through the artwork; `icon`
 * shows centered when there is no art at all. `artId` drives the
 * shared-element transition (motion.img); undefined renders a plain <img> —
 * swapping element type unmounts the motion.img, which is what actually frees
 * the layoutId for another surface.
 */
export function CardArt({
  wide,
  fallback,
  artId,
  icon,
}: {
  wide: string | null;
  fallback: string | null;
  artId?: string;
  icon: ReactNode;
}) {
  const wideUrl = imgUrl(wide);
  const fallbackUrl = imgUrl(fallback);
  // The blurred backdrop is a CSS background (no onError) — probe the proxy
  // and fall back to the direct URL if it fails.
  const fallbackBg = useProxiedBgUrl(fallback);
  if (wideUrl) {
    return (
      <>
        {/* full-bleed cover art, sharp — a left-side gradient (in the app's
            own ink colors) carries the text instead of blurring the art */}
        {artId === undefined ? (
          <img src={wideUrl} alt="" onError={imgUrlFallback} className={ART_IMG_CLASS} loading="lazy" />
        ) : (
          <motion.img
            src={wideUrl}
            alt=""
            layoutId={artId}
            onError={imgUrlFallback}
            className={ART_IMG_CLASS}
            loading="lazy"
          />
        )}
        <div className="absolute inset-0 bg-gradient-to-r from-ink-850 from-10% via-ink-850/85 via-45% to-transparent to-[90%]" />
        <div className="absolute inset-0 bg-gradient-to-t from-ink-850/40 to-transparent" />
      </>
    );
  }
  if (fallbackUrl) {
    return (
      <>
        {/* no landscape art available — this source is portrait/square, so
            blur it into a soft ambient backdrop instead of hard-cropping it */}
        <div
          className="pointer-events-none absolute inset-0 scale-110 bg-cover bg-center opacity-[0.16] blur-md transition-opacity duration-300 group-hover:opacity-[0.24]"
          style={{ backgroundImage: `url(${fallbackBg ?? fallbackUrl})` }}
        />
        <div className="absolute inset-0 bg-gradient-to-r from-ink-850 via-ink-850/70 to-ink-850/95" />
      </>
    );
  }
  return <div className="absolute inset-0 flex items-center justify-center text-faint">{icon}</div>;
}
