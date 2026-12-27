import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { matchPath, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { api } from "../api";
import { backgroundSizeFor, bannerArt } from "../lib/art";
import { imgUrl } from "../lib/imgUrl";
import { FADE, useBackdropTransition } from "../lib/motion";
import { useSettings } from "../store/settingsStore";

interface BackdropArt {
  id: string;
  url: string;
  fit: string;
}

/**
 * The full-page art backdrop for /games/:id, rendered at the shell level
 * (fixed, -z-10) instead of inside the page. That frees <main> to carry a
 * transform for page transitions — a transformed ancestor would otherwise
 * become the containing block for this fixed layer, trapping it inside
 * <main>'s box.
 *
 * Keyed by game id inside its own AnimatePresence: game → game cross-fades
 * old art into new, leaving the route fades the art out over the ambient
 * background. The next image is decoded before it becomes current, so the
 * cross-fade never lands on a blank frame.
 */
export function RouteBackdrop() {
  const location = useLocation();
  const id = matchPath("/games/:id", location.pathname)?.params.id ?? null;
  const backdropTrans = useBackdropTransition();
  const backdropPref = useSettings((s) => s.backdrop);
  const artOpacity = backdropPref === "subtle" ? "opacity-40" : "opacity-70";
  const [current, setCurrent] = useState<BackdropArt | null>(null);
  const gameId = id === null ? null : Number(id);
  const { data: game } = useQuery({
    queryKey: ["game", gameId],
    queryFn: () => api.gameDetail(gameId as number),
    enabled: gameId !== null,
  });

  useEffect(() => {
    if (!id) {
      setCurrent(null);
      return;
    }
    if (!game) return;
    const raw = bannerArt(game);
    if (!raw) {
      setCurrent(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        // Load through the same-origin proxy first (CDN-blocked clients need
        // it); if the proxy errors — e.g. the art is over the proxy's size
        // cap and returns 502 — fall back to the direct URL, which the browser
        // fetches without any server-side cap.
        const proxied = imgUrl(raw);
        const load = async (src: string): Promise<HTMLImageElement> => {
          const img = new Image();
          img.src = src;
          try {
            await img.decode();
          } catch {
            // jsdom and older engines: fall back to the load event — but only
            // if it hasn't already fired, or the promise would never resolve.
            if (!img.complete) {
              await new Promise((res) => {
                img.onload = res;
                img.onerror = res;
              });
            }
          }
          if (img.naturalWidth === 0) throw new Error(`image failed to load: ${src}`);
          return img;
        };
        let url = proxied;
        let img: HTMLImageElement;
        try {
          img = await load(proxied);
        } catch {
          if (proxied === raw) throw new Error("no usable art");
          url = raw;
          img = await load(raw);
        }
        if (cancelled) return;
        setCurrent({ id, url, fit: backgroundSizeFor(img.naturalWidth, img.naturalHeight) });
      } catch {
        // request failed mid-navigation — keep whatever art is showing
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, game]);

  return (
    <AnimatePresence>
      {current && backdropPref !== "off" && (
        <motion.div
          key={current.id}
          data-testid="route-backdrop"
          aria-hidden
          className="fixed inset-0 -z-10 overflow-hidden"
          {...FADE}
          transition={backdropTrans}
        >
          {current.fit === "cover" ? (
            // landscape art: single sharp cover layer
            <div
              className={`absolute inset-0 bg-no-repeat bg-cover bg-center ${artOpacity}`}
              style={{ backgroundImage: `url(${current.url})` }}
            />
          ) : (
            <>
              {/* portrait art: blurred cover fill so the sides aren't empty
                  bands, then the sharp height-fitted image centered on top */}
              <div
                className={`absolute inset-0 scale-110 bg-no-repeat bg-cover bg-center ${artOpacity} blur-md`}
                style={{ backgroundImage: `url(${current.url})` }}
              />
              <div
                className={`absolute inset-0 bg-no-repeat bg-center ${artOpacity}`}
                style={{ backgroundImage: `url(${current.url})`, backgroundSize: current.fit }}
              />
            </>
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-ink-950 via-ink-950/70 to-ink-950/30" />
        </motion.div>
      )}
    </AnimatePresence>
  );
}
