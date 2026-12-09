import { Link } from "react-router-dom";
import { motion } from "motion/react";
import { Trophy, Clock, Calendar, Hourglass, CheckCircle2 } from "lucide-react";
import type { Game, GameDeck } from "../../types";
import { fmtPlaytime, fmtDate, fmtHours } from "../../lib/format";
import { imgUrl, imgUrlFallback, useProxiedBgUrl } from "../../lib/imgUrl";
import { platformLabel } from "../../lib/platforms";
import { PlatformBadge } from "../../components/PlatformBadge.tsx";
import { ProgressBar, Surface, Tag } from "../../components/ui.tsx";

// Only sgdb_cover_url is genuine landscape art (SGDB's 460x215/920x430 grids,
// close to this card's aspect ratio). igdb_cover_url is IGDB's t_cover_big_2x
// (portrait box art) and icon_url is a small square Steam icon — center-cropping
// either of those to fill a wide card just slices through the artwork/logo.
function landscapeArt(g: Game): string | null {
  return imgUrl(g.sgdb_cover_url);
}

function fallbackArt(g: Game): string | null {
  // raw URL — the caller proxies for <img> and probes for CSS backgrounds
  return g.igdb_cover_url || g.icon_url;
}

export function GameCard({
  game,
  onClick,
  to,
  showRemaining,
  deck,
  selected,
  artLayoutId,
}: {
  game: Game;
  onClick?: () => void;
  // Route to navigate to on activation. When set, the card renders as a real
  // link (cmd-click / copy-link work); without it, a <button> (used for
  // deck expand and multi-select toggle, which are actions, not navigation).
  to?: string;
  // Surfaces the estimated hours left to 100%. Only shown when that's what
  // the list is ordered by, so the ordering is legible instead of looking
  // arbitrary — it's noise on every other sort.
  showRemaining?: boolean;
  // The aggregate front card of a deck: summed playtime, the merged progress
  // bar and a per-platform strip stand in for this entry's own numbers.
  deck?: GameDeck;
  // Multi-select (grouping) state: highlighted, nothing else changes here.
  selected?: boolean;
  // Overrides the shared-element layoutId on the wide art; null renders a
  // plain <img> instead of motion.img. A layoutId must have exactly one
  // mounted holder at any time — and motion only UNREGISTERS a layoutId on
  // unmount (changing/removing the prop on a mounted element is a no-op), so
  // the holder must actually unmount. Surfaces that render the same game
  // next to its source (the deck fan) pass a namespaced id ("deck-art-…")
  // instead of the default "game-art-…".
  artLayoutId?: string | null;
}) {
  const wide = landscapeArt(game);
  const fallbackRaw = !wide ? fallbackArt(game) : null;
  const fallback = imgUrl(fallbackRaw);
  // The blurred backdrop is a CSS background (no onError) — probe the proxy
  // and fall back to the direct URL if it fails.
  const fallbackBg = useProxiedBgUrl(fallbackRaw);
  const artId = artLayoutId === null ? undefined : (artLayoutId ?? `game-art-${game.platform_game_id}`);
  const pct = Math.round(deck?.progress?.pct ?? game.completion_pct ?? 0);
  const playtime = fmtPlaytime(deck?.playtime_minutes ?? game.playtime_minutes);
  const played = fmtDate(game.last_played_at);
  const remaining = showRemaining ? fmtHours(game.hltb_remaining) : null;
  const tag =
    pct >= 100
      ? { label: "Mastered", cls: "bg-accent/20 text-accent ring-1 ring-inset ring-accent/30" }
      : pct >= 80
        ? { label: "Finished", cls: "bg-good/15 text-good ring-1 ring-inset ring-good/25" }
        : null;

  return (
    <Surface
      as={to ? Link : "button"}
      to={to}
      onClick={onClick}
      aria-pressed={selected}
      hover
      className={`group relative flex h-32 w-full overflow-hidden text-left${selected ? " ring-2 ring-accent" : ""}`}
    >
      {selected && <CheckCircle2 size={20} className="absolute left-2 top-2 z-20 text-accent" />}
      {wide ? (
        <>
          {/* full-bleed cover art, sharp — a left-side gradient (in the app's
              own ink colors) carries the text instead of blurring the art */}
          {artId === undefined ? (
            // No shared element on this surface (deck front while expanded):
            // a plain <img> — swapping element type unmounts the motion.img,
            // which is what actually frees the layoutId for the fan card.
            <img
              src={wide}
              alt=""
              onError={imgUrlFallback}
              className="pointer-events-none absolute inset-0 h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
              loading="lazy"
            />
          ) : (
            <motion.img
              src={wide}
              alt=""
              layoutId={artId}
              onError={imgUrlFallback}
              className="pointer-events-none absolute inset-0 h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
              loading="lazy"
            />
          )}
          <div className="absolute inset-0 bg-gradient-to-r from-ink-850 from-10% via-ink-850/85 via-45% to-transparent to-[90%]" />
          <div className="absolute inset-0 bg-gradient-to-t from-ink-850/40 to-transparent" />
        </>
      ) : fallback ? (
        <>
          {/* no landscape art available — this source is portrait/square, so
              blur it into a soft ambient backdrop instead of hard-cropping it */}
          <div
            className="pointer-events-none absolute inset-0 scale-110 bg-cover bg-center opacity-[0.16] blur-md transition-opacity duration-300 group-hover:opacity-[0.24]"
            style={{ backgroundImage: `url(${fallbackBg ?? fallback})` }}
          />
          <div className="absolute inset-0 bg-gradient-to-r from-ink-850 via-ink-850/70 to-ink-850/95" />
        </>
      ) : (
        <div className="absolute inset-0 flex items-center justify-center text-faint">
          <Trophy size={22} />
        </div>
      )}

      {/* on the fallback path, show the actual art crisply in a properly-fit
          box instead of only as an unrecognizable blur */}
      {fallback && (
        <div className="relative z-10 flex flex-shrink-0 items-center pl-4">
          <img
            src={fallback}
            alt=""
            onError={imgUrlFallback}
            className="h-24 w-16 rounded-md object-cover ring-1 ring-black/40"
            loading="lazy"
          />
        </div>
      )}

      {/* content */}
      <div className="relative z-10 flex min-w-0 flex-1 flex-col justify-center gap-1.5 px-4 py-3">
        <div className="flex items-start justify-between gap-2">
          <h3 className="truncate text-[15px] font-semibold text-slate-100 drop-shadow-sm">{game.name}</h3>
          {tag && (
            <Tag size="xs" className={`flex-shrink-0 ${tag.cls}`}>
              {tag.label}
            </Tag>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
          {!deck && (
            <span className="inline-flex items-center gap-1">
              <Trophy size={12} className="text-faint" />
              {game.earned_achievements} / {game.total_achievements}
            </span>
          )}
          {playtime && (
            <span className="inline-flex items-center gap-1">
              <Clock size={12} className="text-faint" />
              {playtime}
            </span>
          )}
          {played && (
            <span className="inline-flex items-center gap-1">
              <Calendar size={12} className="text-faint" />
              {played}
            </span>
          )}
          {remaining && (
            <span className="inline-flex items-center gap-1 font-medium text-slate-300">
              <Hourglass size={12} className="text-faint" />
              ~{remaining} to 100%
            </span>
          )}
        </div>

        {/* progress */}
        <div className="flex items-center gap-2">
          <ProgressBar
            pct={pct}
            className="h-1.5 max-w-56 flex-1"
            title={
              deck?.progress
                ? `${deck.progress.earned} of ${deck.progress.total} achievements unlocked across all platforms`
                : undefined
            }
          />
          <span className="w-9 text-right text-[11px] font-medium tabular-nums text-muted">{pct}%</span>
        </div>

        <div>
          {deck ? (
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] font-semibold text-muted">
              {deck.members.map((m) => (
                <span
                  key={m.platform_game_id}
                  aria-label={`${platformLabel(m.platform)} ${Math.round(m.completion_pct)}%`}
                  className="inline-flex items-center gap-1"
                >
                  <PlatformBadge platform={m.platform} console={m.psn_console} />
                  {Math.round(m.completion_pct)}%
                </span>
              ))}
            </div>
          ) : (
            <PlatformBadge platform={game.platform} console={game.psn_console} />
          )}
        </div>
      </div>
    </Surface>
  );
}
