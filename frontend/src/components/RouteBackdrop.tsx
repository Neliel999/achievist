import { useEffect, useState } from "react";
import { matchPath, useLocation } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { api } from "../api";
import { backgroundSizeFor, bannerArt } from "../lib/art";

interface BackdropArt {
  id: string;
  url: string;
  fit: string;
}

/**
 * The full-page art backdrop for /games/:id, rendered at the shell level
 * (fixed, -z-10) instead of inside the page. That frees <main> to carry a
 * transform for page transitions — a transformed ancestor would otherwise
 * trap this fixed layer inside <main>'s box (the 7ab8910 trap).
 *
 * Keyed by game id inside its own AnimatePresence: game → game cross-fades
 * old art into new, leaving the route fades the art out over the ambient
 * background. The next image is decoded before it becomes current, so the
 * cross-fade never lands on a blank frame.
 */
export function RouteBackdrop() {
  const location = useLocation();
  const id = matchPath("/games/:id", location.pathname)?.params.id ?? null;
  const reducedMotion = useReducedMotion();
  const [current, setCurrent] = useState<BackdropArt | null>(null);

  useEffect(() => {
    if (!id) {
      setCurrent(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const g = await api.gameDetail(Number(id));
        const url = bannerArt(g);
        if (cancelled) return;
        if (!url) {
          setCurrent(null);
          return;
        }
        const img = new Image();
        img.src = url;
        try {
          await img.decode();
        } catch {
          // jsdom and older engines: fall back to the load event
          await new Promise((res) => {
            img.onload = res;
            img.onerror = res;
          });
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
  }, [id]);

  return (
    <AnimatePresence>
      {current && (
        <motion.div
          key={current.id}
          data-testid="route-backdrop"
          aria-hidden
          className="fixed inset-0 -z-10 overflow-hidden"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: reducedMotion ? 0 : 0.3, ease: "easeOut" }}
        >
          {current.fit === "cover" ? (
            // landscape art: single sharp cover layer
            <div
              className="absolute inset-0 bg-no-repeat bg-cover bg-center opacity-70"
              style={{ backgroundImage: `url(${current.url})` }}
            />
          ) : (
            <>
              {/* portrait art: blurred cover fill so the sides aren't empty
                  bands, then the sharp height-fitted image centered on top */}
              <div
                className="absolute inset-0 scale-110 bg-no-repeat bg-cover bg-center opacity-70 blur-md"
                style={{ backgroundImage: `url(${current.url})` }}
              />
              <div
                className="absolute inset-0 bg-no-repeat bg-center opacity-70"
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
