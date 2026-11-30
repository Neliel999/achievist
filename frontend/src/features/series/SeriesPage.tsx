import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Layers, Plus, Trophy } from "lucide-react";
import { api } from "../../api";
import type { SeriesSummary } from "../../types";
import { SeriesEditModal } from "../../components/SeriesEditModal";
import { Skeleton } from "../../components/Skeleton";
import { useAuth } from "../../lib/auth";

export function SeriesPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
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
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="rounded-card border border-line bg-ink-850 p-4">
              <Skeleton className="h-5 w-1/2" />
              <Skeleton className="mt-3 h-3 w-2/3" />
              <Skeleton className="mt-3 h-1.5 w-full" />
            </div>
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

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {series?.map((s) => (
          <SeriesCard key={s.id} series={s} onClick={() => navigate(`/series/${s.slug}`)} />
        ))}
      </div>

      {creating && <SeriesEditModal series={null} onClose={() => setCreating(false)} onSaved={load} />}
    </div>
  );
}

function SeriesCard({ series: s, onClick }: { series: SeriesSummary; onClick: () => void }) {
  const pct = Math.round(s.completion_pct ?? 0);
  return (
    <button
      onClick={onClick}
      className="group flex flex-col gap-2 rounded-card border border-line bg-ink-850 p-4 text-left transition hover:border-ink-600 hover:bg-ink-800"
    >
      <div className="flex items-center gap-2.5">
        {s.icon_url ? (
          <img
            src={s.icon_url}
            alt=""
            className="h-9 w-9 flex-shrink-0 rounded-md object-cover"
            loading="lazy"
          />
        ) : (
          <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-md bg-ink-900 text-faint">
            <Layers size={16} />
          </div>
        )}
        <div className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-100">{s.name}</div>
        <span className="flex-shrink-0 text-xs font-medium tabular-nums text-muted">{pct}%</span>
      </div>
      {s.description && <div className="truncate text-xs text-muted">{s.description}</div>}
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-700">
        <div
          className={`h-full rounded-full ${pct >= 100 ? "bg-accent" : "bg-accent-soft"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="flex items-center gap-3 text-[11px] text-muted">
        <span>
          {s.completed_count}/{s.game_count} games
        </span>
        <span className="inline-flex items-center gap-1">
          <Trophy size={11} className="text-faint" />
          {s.total_earned}/{s.total_possible}
        </span>
      </div>
    </button>
  );
}
