import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Layers, Pencil, Plus, Search } from "lucide-react";
import { api } from "../../api";
import type { Game, SeriesDetail, SeriesGame } from "../../types";
import { SeriesGameRow } from "../../components/SeriesGameRow";
import { SeriesEditModal } from "../../components/SeriesEditModal";
import { GameRowSkeleton } from "../../components/Skeleton";
import { useAuth } from "../../lib/auth";
import { useToast } from "../../lib/toast";
import { fmtNum } from "../../lib/format";

const ENTRY_TYPES = ["main", "spin-off", "remake", "collection"];

export function SeriesDetailPage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const toast = useToast();
  const [data, setData] = useState<SeriesDetail | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<Game[] | null>(null);
  const [entryType, setEntryType] = useState("main");

  const load = useCallback(() => {
    if (!slug) return;
    api
      .seriesDetail(slug)
      .then((d) => {
        setData(d);
        setNotFound(false);
        setError(null);
      })
      .catch((e) => {
        const msg = String(e instanceof Error ? e.message : e);
        if (msg.startsWith("404")) setNotFound(true);
        else setError(msg);
      });
  }, [slug]);

  useEffect(() => {
    load();
  }, [load]);

  // Debounced search over the user's own games for the add-game panel.
  useEffect(() => {
    if (!adding) return;
    const t = window.setTimeout(() => {
      api
        .games({ search: search.trim() || undefined, page_size: 20 })
        .then((r) => setResults(r.games))
        .catch(() => setResults([]));
    }, 250);
    return () => window.clearTimeout(t);
  }, [search, adding]);

  async function addGame(gameId: number) {
    if (!data) return;
    try {
      await api.addSeriesGame(data.id, { game_id: gameId, entry_type: entryType });
      toast.success("Added to series");
      setAdding(false);
      setSearch("");
      load();
    } catch (e) {
      toast.error(String(e instanceof Error ? e.message : e));
    }
  }

  async function removeGame(g: SeriesGame) {
    if (!data) return;
    try {
      await api.removeSeriesGame(data.id, g.platform_game_id);
      toast.success(`Removed ${g.name}`);
      load();
    } catch (e) {
      toast.error(String(e instanceof Error ? e.message : e));
    }
  }

  if (notFound) {
    return (
      <div className="py-16 text-center">
        <p className="text-muted">Series not found.</p>
        <button
          onClick={() => navigate("/")}
          className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-900/40 px-3 py-1.5 text-sm text-muted transition hover:bg-ink-800/60 hover:text-slate-200"
        >
          <ArrowLeft size={14} /> Back
        </button>
      </div>
    );
  }

  const pct = Math.round(data?.completion_pct ?? 0);

  return (
    <div>
      <button
        onClick={() => navigate("/")}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted transition hover:text-slate-200"
      >
        <ArrowLeft size={15} /> Back
      </button>

      {!data && !error && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <GameRowSkeleton key={i} />
          ))}
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-300">
          {error}
        </div>
      )}

      {data && (
        <>
          <div className="rounded-card border border-line/50 bg-ink-850/45 p-4 backdrop-blur-md sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                {data.icon_url ? (
                  <img
                    src={data.icon_url}
                    alt=""
                    className="h-11 w-11 flex-shrink-0 rounded-md object-cover ring-1 ring-black/40"
                  />
                ) : (
                  <div className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-md bg-ink-900 text-faint">
                    <Layers size={20} />
                  </div>
                )}
                <div className="min-w-0">
                  <h2 className="truncate text-lg font-bold text-slate-100 sm:text-xl">{data.name}</h2>
                  {data.description && <p className="mt-0.5 text-sm text-muted">{data.description}</p>}
                </div>
              </div>
              {user.is_admin && (
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setEditing(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-900/40 px-2.5 py-1.5 text-xs font-medium text-muted transition hover:bg-ink-800/60 hover:text-slate-200"
                  >
                    <Pencil size={13} /> Edit
                  </button>
                  <button
                    onClick={() => setAdding((v) => !v)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-2.5 py-1.5 text-xs font-semibold text-white transition hover:bg-accent/90"
                  >
                    <Plus size={13} /> Add game
                  </button>
                </div>
              )}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Games completed" value={`${data.completed_count}/${data.game_count}`} />
              <Stat
                label="Achievements"
                value={`${fmtNum(data.total_earned)}/${fmtNum(data.total_possible)}`}
              />
              <Stat label="Series completion" value={`${pct}%`} />
              <Stat label="Entry count" value={String(data.games.length)} />
            </div>
            <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-ink-700">
              <div
                className={`h-full rounded-full ${pct >= 100 ? "bg-accent" : "bg-accent-soft"}`}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>

          {adding && user.is_admin && (
            <div className="mt-4 rounded-card border border-line bg-ink-850 p-4">
              <div className="flex items-center gap-2">
                <Search size={14} className="flex-shrink-0 text-faint" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search your games…"
                  aria-label="Search your games"
                  className="w-full bg-transparent text-sm text-slate-100 outline-none placeholder:text-faint"
                />
                <select
                  value={entryType}
                  onChange={(e) => setEntryType(e.target.value)}
                  aria-label="Entry type"
                  className="flex-shrink-0 rounded-lg border border-line bg-ink-900 px-2 py-1 text-xs text-slate-200"
                >
                  {ENTRY_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
              {results !== null && results.length === 0 && (
                <p className="mt-2 text-xs text-muted">No matching games.</p>
              )}
              <div className="mt-2 flex flex-col gap-1">
                {results?.map((g) => (
                  <div
                    key={g.platform_game_id}
                    className="flex items-center justify-between gap-2 rounded-md px-2 py-1.5 hover:bg-ink-800"
                  >
                    <span className="min-w-0 flex-1 truncate text-sm text-slate-200">{g.name}</span>
                    <button
                      onClick={() => addGame(g.platform_game_id)}
                      className="flex-shrink-0 rounded-md bg-accent/20 px-2 py-1 text-xs font-semibold text-accent transition hover:bg-accent/30"
                    >
                      Add
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="mt-4 flex flex-col gap-2">
            {data.games.map((g) => (
              <SeriesGameRow
                key={g.game_key}
                game={g}
                onClick={() => navigate(`/games/${g.platform_game_id}`)}
                onRemove={user.is_admin ? () => removeGame(g) : undefined}
              />
            ))}
            {data.games.length === 0 && (
              <div className="rounded-lg border border-line bg-ink-850 p-6 text-center text-sm text-muted">
                No games in this series yet.
              </div>
            )}
          </div>
        </>
      )}

      {editing && data && (
        <SeriesEditModal series={data} onClose={() => setEditing(false)} onSaved={load} />
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-line bg-ink-900/60 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-faint">{label}</div>
      <div className="mt-0.5 text-sm font-semibold tabular-nums text-slate-100">{value}</div>
    </div>
  );
}
