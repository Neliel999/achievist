import { useCallback, useEffect, useRef, useState } from "react";
import { Download, RefreshCw, Sparkles } from "lucide-react";
import { PlatformBadge } from "./PlatformBadge";
import { useAuth } from "../lib/auth";
import { platformLabel } from "../lib/platforms";
import type { RecapResponse } from "../types";

const CARD_COUNT = 6;
const SWIPE_PX = 50;

function isTypingTarget(el: EventTarget | null): boolean {
  const node = el as HTMLElement | null;
  if (!node) return false;
  const tag = node.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || node.isContentEditable;
}

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
}

/** Counts up to `value` over ~900ms; renders the final value immediately when
 *  the user prefers reduced motion. */
function CountUp({ value, reduced }: { value: number; reduced: boolean }) {
  const [display, setDisplay] = useState(reduced ? value : 0);
  useEffect(() => {
    if (reduced) {
      setDisplay(value);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const tick = (t: number) => {
      const p = Math.min(1, (t - start) / 900);
      setDisplay(Math.round(value * p));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, reduced]);
  return <>{display.toLocaleString()}</>;
}

function CoverageNote({ recap }: { recap: RecapResponse }) {
  if (recap.coverage.missing_timestamp <= 0) return null;
  return (
    <p className="mt-4 text-xs leading-relaxed text-muted">
      Counts only achievements with a known unlock date — {recap.coverage.missing_timestamp}{" "}
      {recap.coverage.missing_timestamp === 1 ? "unlock has" : "unlocks have"} no timestamp and{" "}
      {recap.coverage.missing_timestamp === 1 ? "is" : "are"} not included.
    </p>
  );
}

export function RecapStory({ recap, onRefresh }: { recap: RecapResponse; onRefresh: () => void }) {
  const { user } = useAuth();
  const [index, setIndex] = useState(0);
  const reduced = useRef(prefersReducedMotion()).current;
  const pointerX = useRef<number | null>(null);

  const go = useCallback((i: number) => setIndex(Math.max(0, Math.min(CARD_COUNT - 1, i))), []);
  const next = useCallback(() => go(index + 1), [go, index]);
  const prev = useCallback(() => go(index - 1), [go, index]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (isTypingTarget(e.target)) return;
      if (e.key === "ArrowRight") next();
      else if (e.key === "ArrowLeft") prev();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [next, prev]);

  const name = user.display_name || user.username;
  const goty = recap.game_of_the_year;
  const maxPlatform = Math.max(1, ...recap.platforms.map((p) => p.unlocks));

  const cards = [
    // 1. Opening
    <div key="open" className="flex flex-col items-center text-center">
      {user.avatar_url ? (
        <img src={user.avatar_url} alt="" className="h-20 w-20 rounded-full object-cover ring-2 ring-accent/50" />
      ) : (
        <div className="flex h-20 w-20 items-center justify-center rounded-full bg-ink-800 text-3xl font-bold text-accent ring-2 ring-accent/50">
          {name.charAt(0).toUpperCase()}
        </div>
      )}
      <div className="mt-4 text-lg font-semibold text-slate-100">{name}</div>
      <div className="mt-6 text-7xl font-bold tracking-tight text-slate-100">{recap.year}</div>
      <div className="mt-3 flex items-center gap-2 text-sm font-medium text-accent">
        <Sparkles size={16} /> Your year in review
      </div>
    </div>,
    // 2. Total unlocks
    <div key="unlocks" className="flex flex-col items-center text-center">
      <div className="text-xs uppercase tracking-widest text-faint">Achievements unlocked</div>
      <div className="mt-3 text-7xl font-bold tabular-nums text-slate-100">
        <CountUp value={recap.totals.unlocks} reduced={reduced} />
      </div>
      <div className="mt-3 text-sm text-muted">
        across {recap.totals.games_played} {recap.totals.games_played === 1 ? "game" : "games"}
      </div>
      <CoverageNote recap={recap} />
    </div>,
    // 3. Game of the year
    <div key="goty" className="flex w-full max-w-md flex-col items-center text-center">
      <div className="text-xs uppercase tracking-widest text-faint">Game of the year</div>
      {goty ? (
        <>
          {goty.cover_url ? (
            <img
              src={goty.cover_url}
              alt=""
              className="mt-4 max-h-72 w-auto rounded-card object-cover ring-1 ring-line"
            />
          ) : null}
          <div className="mt-4 text-2xl font-bold text-slate-100">{goty.name}</div>
          <div className="mt-2 flex items-center gap-2">
            <PlatformBadge platform={goty.platform} />
            <span className="text-sm text-muted">
              {goty.unlocks} {goty.unlocks === 1 ? "unlock" : "unlocks"}
            </span>
          </div>
        </>
      ) : (
        <div className="mt-4 text-sm text-muted">No unlocks with a known date this year.</div>
      )}
    </div>,
    // 4. Platform breakdown
    <div key="platforms" className="flex w-full max-w-md flex-col">
      <div className="text-center text-xs uppercase tracking-widest text-faint">By platform</div>
      <div className="mt-4 space-y-3">
        {recap.platforms.length === 0 && <div className="text-center text-sm text-muted">Nothing this year.</div>}
        {recap.platforms.map((p) => (
          <div key={p.platform}>
            <div className="mb-1 flex items-center justify-between gap-2 text-sm">
              <PlatformBadge platform={p.platform} />
              <span className="tabular-nums text-muted">{p.unlocks}</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-ink-900/80">
              <div
                className="h-full rounded-full bg-accent-soft"
                style={{ width: `${Math.round((p.unlocks / maxPlatform) * 100)}%` }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>,
    // 5. Points + rarest
    <div key="points" className="flex flex-col items-center text-center">
      <div className="text-xs uppercase tracking-widest text-faint">Points earned</div>
      <div className="mt-3 text-6xl font-bold tabular-nums text-slate-100">
        {recap.totals.points.toLocaleString()}
      </div>
      {recap.rarest && (
        <div className="mt-8 w-full max-w-md rounded-card border border-line bg-ink-850 p-4">
          <div className="text-xs uppercase tracking-widest text-faint">Rarest unlock</div>
          <div className="mt-2 flex items-center gap-3">
            {recap.rarest.icon_url ? (
              <img src={recap.rarest.icon_url} alt="" className="h-10 w-10 shrink-0 rounded" />
            ) : (
              <div className="h-10 w-10 shrink-0 rounded bg-ink-700" />
            )}
            <div className="min-w-0 text-left">
              <div className="truncate text-sm font-medium text-slate-100">{recap.rarest.name ?? "Unnamed"}</div>
              <div className="truncate text-xs text-muted">
                {recap.rarest.game_name} · {platformLabel(recap.rarest.platform)}
              </div>
            </div>
            <div className="ml-auto shrink-0 text-sm font-semibold text-warn">{recap.rarest.rarity_pct}%</div>
          </div>
        </div>
      )}
    </div>,
    // 6. Closing summary + share
    <div key="closing" className="flex w-full max-w-md flex-col items-center text-center">
      <div className="text-4xl font-bold text-slate-100">{recap.year} wrapped</div>
      <div className="mt-4 text-sm leading-relaxed text-muted">
        {recap.totals.unlocks.toLocaleString()} achievements · {recap.totals.points.toLocaleString()} points ·{" "}
        {recap.totals.games_played} games
        {recap.mastered_tier?.tier
          ? ` · ${recap.totals.mastered_total} mastered (${recap.mastered_tier.tier} tier)`
          : ""}
      </div>
      <CoverageNote recap={recap} />
      <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
        <a
          href={`/api/recap/${recap.year}/share.png`}
          download={`${recap.year}-achievist-recap.png`}
          className="inline-flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white transition hover:bg-accent/90"
        >
          <Download size={15} /> Download share card (PNG)
        </a>
        <button
          onClick={onRefresh}
          className="inline-flex items-center gap-2 rounded-lg border border-line/40 bg-ink-900/40 px-4 py-2 text-sm font-medium text-muted transition hover:bg-ink-800/60 hover:text-slate-200"
        >
          <RefreshCw size={15} /> Refresh
        </button>
      </div>
    </div>,
  ];

  return (
    <div className="recap-story">
      <div className="recap-progress mb-4 flex gap-1.5" aria-hidden="true">
        {cards.map((_, i) => (
          <div
            key={i}
            className={`recap-progress-segment h-1 flex-1 rounded-full ${i <= index ? "bg-accent" : "bg-ink-700"}`}
          />
        ))}
      </div>

      <div
        className="relative flex min-h-[60vh] items-center justify-center overflow-hidden rounded-card border border-line bg-ink-900/60 p-6 sm:p-10"
        onPointerDown={(e) => {
          pointerX.current = e.clientX;
        }}
        onPointerUp={(e) => {
          if (pointerX.current === null) return;
          const delta = e.clientX - pointerX.current;
          pointerX.current = null;
          if (delta <= -SWIPE_PX) next();
          else if (delta >= SWIPE_PX) prev();
        }}
      >
        <button aria-label="Previous card" onClick={prev} className="absolute inset-y-0 left-0 w-[30%] cursor-pointer" />
        <button aria-label="Next card" onClick={next} className="absolute inset-y-0 right-0 w-[70%] cursor-pointer" />
        <div
          key={index}
          data-testid={`recap-card-${index}`}
          className="recap-card relative z-10 flex w-full justify-center"
        >
          {cards[index]}
        </div>
      </div>

      <div className="mt-3 text-center text-xs text-faint">
        Tap the sides, swipe, or use ← → · card {index + 1} of {CARD_COUNT}
      </div>
    </div>
  );
}
