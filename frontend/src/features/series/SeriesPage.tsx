import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Layers, Plus, Trophy } from "lucide-react";
import { api } from "../../api";
import type { SeriesSummary } from "../../types";
import { CardArt } from "../../components/CardArt";
import { SeriesEditModal } from "./SeriesEditModal";
import { Skeleton } from "../../components/Skeleton";
import { Surface } from "../../components/ui";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { useAuth } from "../../lib/auth";

export function SeriesPage() {
  const { user } = useAuth();
  const [series, setSeries] = useState<SeriesSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const load = useCallback(() => {
    api
      .seriesList()
      .then((s) => {
        setSeries(s);
        setError(null);
      })
      .catch((e) => setError(String(e instanceof Error ? e.message : e)));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-slate-100">Series</h2>
        {user.is_admin && (
          <button
            onClick={() => setCreating(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-sm font-semibold text-white transition hover:bg-accent/90"
          >
            <Plus size={14} /> New series
          </button>
        )}
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-300">
          {error}
        </div>
      )}

      {!series && !error && (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-36 w-full rounded-card" />
          ))}
        </div>
      )}

      {series && series.length === 0 && (
        <div className="rounded-card border border-line bg-ink-850 p-8 text-center text-sm text-muted">
          No series yet.
          {user.is_admin &&
            " Create one with the button above — a series groups your games (e.g. Persona) and aggregates progress across them."}
        </div>
      )}

      <div className="flex flex-col gap-3">
        {series?.map((s) => (
          <SeriesCard key={s.id} series={s} />
        ))}
      </div>

      {creating && <SeriesEditModal series={null} onClose={() => setCreating(false)} onSaved={load} />}
    </div>
  );
}

// Same card language as the Games tab: full-bleed SGDB hero covering the whole
// card (falling back to the icon as ambient art), left gradient carrying the
// text, progress bar at the bottom — a touch taller than a game card.
function SeriesCard({ series: s }: { series: SeriesSummary }) {
  const pct = Math.round(s.completion_pct ?? 0);
  const tag =
    pct >= 100 ? { label: "Mastered", cls: "bg-accent/20 text-accent" } :
    pct >= 80 ? { label: "Finished", cls: "bg-good/15 text-good" } :
    null;
  return (
    <Surface
      as={Link}
      to={`/series/${s.slug}`}
      hover
      className="group relative flex h-36 w-full overflow-hidden text-left"
    >
      {/* artId shares the hero with the detail page header, so navigating
          cross-fades the card art into the header art (same as game cards) */}
      <CardArt wide={s.hero_url} fallback={s.icon_url} artId={`series-art-${s.id}`} icon={<Layers size={22} />} />

      {/* on the fallback path, show the icon crisply in a properly-fit box
          instead of only as an unrecognizable blur */}
      {s.icon_url && !s.hero_url && (
        <div className="relative z-10 flex flex-shrink-0 items-center pl-4">
          <img
            src={imgUrl(s.icon_url)}
            alt=""
            onError={imgUrlFallback}
            className="h-20 w-20 rounded-md object-cover ring-1 ring-black/40"
            loading="lazy"
          />
        </div>
      )}

      <div className="relative z-10 flex min-w-0 flex-1 flex-col justify-center gap-1.5 px-4 py-3">
        <div className="flex items-start justify-between gap-2">
          <h3 className="truncate text-[15px] font-semibold text-slate-100 drop-shadow-sm">{s.name}</h3>
          {tag && (
            <span className={`flex-shrink-0 rounded-md px-2 py-0.5 text-[10px] font-semibold ${tag.cls}`}>
              {tag.label}
            </span>
          )}
        </div>

        {s.description && <div className="line-clamp-1 text-xs text-muted">{s.description}</div>}

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
          <span>
            {s.completed_count}/{s.game_count} games
          </span>
          <span className="inline-flex items-center gap-1">
            <Trophy size={12} className="text-faint" />
            {s.total_earned}/{s.total_possible}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <div
            role="progressbar"
            aria-label="Series progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            className="h-1.5 max-w-56 flex-1 overflow-hidden rounded-full bg-ink-900/80"
          >
            <div
              className={`h-full rounded-full ${pct >= 100 ? "bg-accent" : "bg-accent-soft"}`}
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="w-9 text-right text-[11px] font-medium tabular-nums text-muted">{pct}%</span>
        </div>
      </div>
    </Surface>
  );
}
