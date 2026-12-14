import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { motion } from "motion/react";
import { ArrowLeft, CheckCircle2, Layers, ListChecks, Pencil, Plus, Search, Trophy } from "lucide-react";
import { api } from "../../api";
import type { Game, SeriesDetail, SeriesGame } from "../../types";
import { ENTRY_TYPE_LABELS, SeriesGameRow } from "./SeriesGameRow";
import { SeriesEditModal } from "./SeriesEditModal";
import { GameRowSkeleton } from "../../components/Skeleton";
import { Button, ProgressBar, StatTile, Surface } from "../../components/ui";
import { PlatformBadge } from "../../components/PlatformBadge";
import { useAuth } from "../../lib/auth";
import { useToast } from "../../lib/toast";
import { fmtNum } from "../../lib/format";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";

const ENTRY_TYPES = Object.keys(ENTRY_TYPE_LABELS);

export function SeriesDetailPage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const toast = useToast();
  const [data, setData] = useState<SeriesDetail | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [entryFilter, setEntryFilter] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<Game[] | null>(null);
  const [panelTypes, setPanelTypes] = useState<string[]>(["main"]);
  const [selected, setSelected] = useState<Set<number>>(new Set());

  const load = useCallback(() => {
    if (!slug) return;
    api
      .seriesDetail(slug, entryFilter ?? undefined)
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
  }, [slug, entryFilter]);

  useEffect(() => {
    load();
  }, [load]);

  // Debounced search over the user's own games for the add-game panel.
  useEffect(() => {
    if (!adding) return;
    const t = window.setTimeout(() => {
      api
        .games({ search: search.trim() || undefined, page_size: 50 })
        .then((r) => setResults(r.games))
        .catch(() => setResults([]));
    }, 250);
    return () => window.clearTimeout(t);
  }, [search, adding]);

  function togglePanelType(t: string) {
    setPanelTypes((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));
  }

  function toggleSelected(gameId: number) {
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(gameId)) next.delete(gameId);
      else next.add(gameId);
      return next;
    });
  }

  async function addOne(gameId: number) {
    if (!data) return;
    try {
      await api.addSeriesGame(data.id, { game_id: gameId, entry_types: panelTypes });
      toast.success("Added to series");
      load();
    } catch (e) {
      toast.error(String(e instanceof Error ? e.message : e));
    }
  }

  async function addSelected() {
    if (!data || selected.size === 0) return;
    try {
      const res = await api.addSeriesGamesBulk(data.id, {
        game_ids: [...selected],
        entry_types: panelTypes,
      });
      toast.success(
        `Added ${res.added.length} game${res.added.length === 1 ? "" : "s"}` +
          (res.skipped.length ? `, skipped ${res.skipped.length} already in the series` : ""),
      );
      setSelected(new Set());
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

  async function toggleTag(g: SeriesGame, tag: string) {
    if (!data) return;
    const next = g.entry_types.includes(tag)
      ? g.entry_types.filter((t) => t !== tag)
      : [...g.entry_types, tag];
    if (next.length === 0) {
      toast.error("A game needs at least one tag — remove the game from the series instead");
      return;
    }
    try {
      await api.updateSeriesGame(data.id, g.platform_game_id, { entry_types: next });
      load();
    } catch (e) {
      toast.error(String(e instanceof Error ? e.message : e));
    }
  }

  if (notFound) {
    return (
      <div className="py-16 text-center">
        <p className="text-muted">Series not found.</p>
        <Button variant="ghost" onClick={() => navigate("/")} className="mt-3">
          <ArrowLeft size={14} /> Back
        </Button>
      </div>
    );
  }

  const pct = Math.round(data?.completion_pct ?? 0);
  // Header hero: the explicit hero art, else the first member's SGDB cover,
  // else the icon — the same fallback chain the list and the route backdrop
  // use — proxied like every other CDN image.
  const heroRaw =
    data?.hero_url ||
    data?.games.find((g) => g.sgdb_cover_url)?.sgdb_cover_url ||
    data?.icon_url ||
    null;
  const hero = heroRaw ? imgUrl(heroRaw) : null;

  return (
    <div>
      <Button variant="ghost" onClick={() => navigate("/series")} className="mb-4 px-2">
        <ArrowLeft size={15} /> Back
      </Button>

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
          <Surface variant="glass" className="p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                {hero && (
                  <motion.img
                    src={hero}
                    alt=""
                    onError={imgUrlFallback}
                    layoutId={`series-art-${data.id}`}
                    className="h-24 w-full flex-shrink-0 rounded-md object-cover ring-1 ring-black/40 sm:h-24 sm:w-40"
                  />
                )}
                {!hero && data.icon_url && (
                  <img
                    src={imgUrl(data.icon_url)}
                    alt=""
                    onError={imgUrlFallback}
                    className="h-11 w-11 flex-shrink-0 rounded-md object-cover ring-1 ring-black/40"
                  />
                )}
                {!hero && !data.icon_url && (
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
                  <Button variant="ghost" onClick={() => setEditing(true)}>
                    <Pencil size={13} /> Edit
                  </Button>
                  <Button onClick={() => setAdding((v) => !v)}>
                    <Plus size={13} /> Add game
                  </Button>
                </div>
              )}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <StatTile
                label="Games completed"
                value={`${data.completed_count}/${data.game_count}`}
                icon={<CheckCircle2 size={18} />}
                tone="good"
              />
              <StatTile
                label="Achievements"
                value={`${fmtNum(data.total_earned)}/${fmtNum(data.total_possible)}`}
                icon={<Trophy size={18} />}
              />
              <StatTile label="Series completion" value={`${pct}%`} icon={<Layers size={18} />} ringPct={pct} />
              <StatTile
                label="Entries"
                value={String(data.games.length)}
                icon={<ListChecks size={18} />}
                tone="warn"
              />
            </div>
            <ProgressBar pct={pct} className="mt-3 h-2 w-full" label="Series progress" />
          </Surface>

          {adding && user.is_admin && (
            <Surface className="mt-4 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <Search size={14} className="flex-shrink-0 text-faint" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search your games…"
                  aria-label="Search your games"
                  className="w-full min-w-40 flex-1 bg-transparent text-sm text-slate-100 outline-none placeholder:text-faint"
                />
                <span className="flex-shrink-0 text-[11px] font-medium text-muted">Tag as:</span>
                {ENTRY_TYPES.map((t) => (
                  <label
                    key={t}
                    className={`inline-flex cursor-pointer items-center gap-1 rounded-md border px-1.5 py-1 text-[11px] font-medium transition ${
                      panelTypes.includes(t)
                        ? "border-accent/40 bg-accent/20 text-accent"
                        : "border-line bg-ink-900 text-muted hover:text-slate-200"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={panelTypes.includes(t)}
                      onChange={() => togglePanelType(t)}
                      className="sr-only"
                    />
                    {ENTRY_TYPE_LABELS[t]}
                  </label>
                ))}
                <Button
                  onClick={addSelected}
                  disabled={selected.size === 0 || panelTypes.length === 0}
                  className="ml-auto flex-shrink-0 px-2.5 py-1.5 text-xs"
                >
                  Add selected ({selected.size})
                </Button>
              </div>
              {results !== null && results.length === 0 && (
                <p className="mt-2 text-xs text-muted">No matching games.</p>
              )}
              <div className="mt-2 flex flex-col gap-1">
                {/* /api/games returns one row per logical game — a game owned
                    on several platforms comes back once, as a deck — so the
                    list can't show the same title twice. Adding uses the
                    representative row's id; the backend cascades the
                    membership to every same-IGDB/deck row. */}
                {results?.map((g) => {
                  const art = imgUrl(g.sgdb_cover_url || g.igdb_cover_url || g.icon_url);
                  const deckMembers = g.deck?.members ?? [];
                  return (
                    <div
                      key={g.platform_game_id}
                      className="flex items-center justify-between gap-2 rounded-md px-2 py-1.5 hover:bg-ink-800"
                    >
                      <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={selected.has(g.platform_game_id)}
                          onChange={() => toggleSelected(g.platform_game_id)}
                          aria-label={`Select ${g.name}`}
                          className="h-3.5 w-3.5 flex-shrink-0 accent-accent"
                        />
                        {art && (
                          <img
                            src={art}
                            alt=""
                            onError={imgUrlFallback}
                            className="h-6 w-10 flex-shrink-0 rounded bg-ink-900 object-cover"
                            loading="lazy"
                          />
                        )}
                        <span className="min-w-0 flex-1 truncate text-sm text-slate-200">{g.name}</span>
                      </label>
                      {/* the deck strip: one console-tagged badge per platform
                          row of the logical game, like the Games tab */}
                      <span className="hidden flex-shrink-0 items-center gap-1.5 sm:flex">
                        {deckMembers.length > 1
                          ? deckMembers.map((m) => (
                              <PlatformBadge
                                key={m.platform_game_id}
                                platform={m.platform}
                                console={m.psn_console}
                              />
                            ))
                          : (
                              <PlatformBadge platform={g.platform} console={g.psn_console} />
                            )}
                      </span>
                      <Button
                        onClick={() => addOne(g.platform_game_id)}
                        className="flex-shrink-0 bg-accent/20 px-2 py-1 text-xs text-accent hover:bg-accent/30"
                      >
                        Add
                      </Button>
                    </div>
                  );
                })}
              </div>
            </Surface>
          )}

          <div className="mt-4 flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[11px] font-medium text-muted">Filter:</span>
            <FilterChip
              label="All"
              active={entryFilter === null}
              onClick={() => setEntryFilter(null)}
            />
            {ENTRY_TYPES.map((t) => (
              <FilterChip
                key={t}
                label={ENTRY_TYPE_LABELS[t]}
                active={entryFilter === t}
                onClick={() => setEntryFilter(entryFilter === t ? null : t)}
              />
            ))}
            <span className="ml-auto text-[11px] text-faint">
              {data.games.length} shown
            </span>
          </div>

          <div className="mt-2 flex flex-col gap-2">
            {data.games.map((g) => (
              <SeriesGameRow
                key={g.game_key}
                game={g}
                to={`/games/${g.platform_game_id}`}
                onRemove={user.is_admin ? () => removeGame(g) : undefined}
                onToggleTag={user.is_admin ? toggleTag : undefined}
              />
            ))}
            {data.games.length === 0 && (
              <Surface className="p-6 text-center text-sm text-muted">
                {entryFilter ? `No games tagged “${ENTRY_TYPE_LABELS[entryFilter] ?? entryFilter}”.` : "No games in this series yet."}
              </Surface>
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

function FilterChip({
  label,
  active,
  onClick,
}: {
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      aria-label={`Filter by ${label}`}
      className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
        active
          ? "border-accent/40 bg-accent/20 text-accent"
          : "border-line bg-ink-900/40 text-muted hover:bg-ink-800/60 hover:text-slate-200"
      }`}
    >
      {label}
    </button>
  );
}
