import { useEffect, useRef, useState } from "react";
import { ImageIcon, Search, X } from "lucide-react";
import { api } from "../../api";
import { useModal } from "../../lib/useModal";
import type { SeriesSummary, SgdbSearchResult } from "../../types";
import { useToast } from "../../lib/toast";

const inputCls =
  "w-full rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint";
const labelCls = "mb-1 block text-xs font-medium text-muted";

export function SeriesEditModal({
  series, // null => create mode
  onClose,
  onSaved,
}: {
  series: SeriesSummary | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(series?.name ?? "");
  const [slug, setSlug] = useState(series?.slug ?? "");
  const [description, setDescription] = useState(series?.description ?? "");
  const [iconUrl, setIconUrl] = useState(series?.icon_url ?? "");
  const [heroUrl, setHeroUrl] = useState(series?.hero_url ?? "");
  const [pickerOpen, setPickerOpen] = useState(false);
  const [sgdbQuery, setSgdbQuery] = useState("");
  const [sgdbResults, setSgdbResults] = useState<SgdbSearchResult[] | null>(null);
  const [sgdbError, setSgdbError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const { titleId, dialogProps } = useModal(onClose);
  const debounceRef = useRef<number | undefined>(undefined);

  function runSgdbSearch(q: string) {
    if (!q.trim()) {
      setSgdbResults([]);
      return;
    }
    setSgdbResults(null);
    setSgdbError(null);
    api
      .sgdbSearch(q)
      .then((r) => {
        if (r.error) {
          setSgdbError(r.error);
          setSgdbResults([]);
        } else {
          setSgdbResults(r.games ?? []);
        }
      })
      .catch((e) => {
        setSgdbError(String(e instanceof Error ? e.message : e));
        setSgdbResults([]);
      });
  }

  // opening the picker searches by the series name right away
  useEffect(() => {
    if (pickerOpen) runSgdbSearch(sgdbQuery || name);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pickerOpen]);

  function onSgdbQueryChange(v: string) {
    setSgdbQuery(v);
    window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => runSgdbSearch(v), 350);
  }

  async function save() {
    setSaving(true);
    try {
      // slug left empty => omitted from the body: the server derives it from
      // the name on create and keeps the current one on edit.
      const body = {
        name: name.trim(),
        slug: slug.trim() || undefined,
        description: description.trim() || null,
        icon_url: iconUrl.trim() || null,
        hero_url: heroUrl.trim() || null,
      };
      if (series) {
        await api.updateSeries(series.id, body);
      } else {
        await api.createSeries(body);
      }
      toast.success(series ? "Series updated" : "Series created");
      onSaved();
      onClose();
    } catch (e) {
      toast.error(String(e instanceof Error ? e.message : e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4"
      onClick={(e) => {
        e.stopPropagation();
        onClose();
      }}
    >
      <div
        {...dialogProps}
        className="flex max-h-[90vh] w-full max-w-sm flex-col overflow-y-auto rounded-card border border-line bg-ink-850 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-line p-4">
          <h2 id={titleId} className="text-base font-semibold text-slate-100">
            {series ? "Edit series" : "New series"}
          </h2>
          <button
            onClick={onClose}
            aria-label="Close series editor"
            className="rounded-lg p-1.5 text-muted transition hover:bg-ink-800 hover:text-slate-200"
          >
            <X size={18} />
          </button>
        </div>

        <div className="space-y-4 p-4">
          <div>
            <label htmlFor="series-name" className={labelCls}>Name</label>
            <input
              id="series-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Persona"
              className={inputCls}
            />
          </div>
          <div>
            <label htmlFor="series-slug" className={labelCls}>Slug</label>
            <input
              id="series-slug"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              placeholder="auto from name"
              className={inputCls}
            />
            <p className="mt-1 text-xs text-faint">Lowercase hyphenated, used in the URL. Leave empty to derive it from the name.</p>
          </div>
          <div>
            <label htmlFor="series-description" className={labelCls}>Description</label>
            <textarea
              id="series-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
              placeholder="What ties these games together…"
              className={`${inputCls} resize-y`}
            />
          </div>
          <div>
            <label htmlFor="series-icon-url" className={labelCls}>Icon URL</label>
            <input
              id="series-icon-url"
              value={iconUrl}
              onChange={(e) => setIconUrl(e.target.value)}
              placeholder="https://…"
              className={inputCls}
            />
            {iconUrl.trim() && (
              <img
                src={iconUrl.trim()}
                alt=""
                className="mt-2 h-10 w-10 rounded-md object-cover ring-1 ring-black/40"
                onError={(e) => (e.currentTarget.style.visibility = "hidden")}
                onLoad={(e) => (e.currentTarget.style.visibility = "visible")}
              />
            )}
          </div>
          <div>
            <label htmlFor="series-hero-url" className={labelCls}>
              Hero image (full-bleed on the series card)
            </label>
            <div className="flex gap-2">
              <input
                id="series-hero-url"
                value={heroUrl}
                onChange={(e) => setHeroUrl(e.target.value)}
                placeholder="https://… (SteamGridDB hero, or any landscape image)"
                className={inputCls}
              />
              <button
                type="button"
                onClick={() => setPickerOpen((v) => !v)}
                aria-pressed={pickerOpen}
                title="Pick a hero from SteamGridDB"
                className={`inline-flex flex-shrink-0 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition ${
                  pickerOpen
                    ? "border-accent/40 bg-accent/20 text-accent"
                    : "border-line bg-ink-900 text-muted hover:text-slate-200"
                }`}
              >
                <ImageIcon size={14} /> SteamGridDB
              </button>
            </div>
            {heroUrl.trim() && (
              <img
                src={heroUrl.trim()}
                alt=""
                className="mt-2 h-16 w-32 rounded-md object-cover ring-1 ring-black/40"
                onError={(e) => (e.currentTarget.style.visibility = "hidden")}
                onLoad={(e) => (e.currentTarget.style.visibility = "visible")}
              />
            )}
            {pickerOpen && (
              <div className="mt-2 rounded-lg border border-line bg-ink-900 p-2">
                <div className="flex items-center gap-2 rounded-md border border-line bg-ink-850 px-2 py-1.5">
                  <Search size={13} className="flex-shrink-0 text-faint" />
                  <input
                    value={sgdbQuery}
                    onChange={(e) => onSgdbQueryChange(e.target.value)}
                    placeholder="Search SteamGridDB…"
                    aria-label="Search SteamGridDB for a hero"
                    className="w-full bg-transparent text-xs text-slate-100 outline-none placeholder:text-faint"
                  />
                </div>
                <div className="mt-2 max-h-48 space-y-3 overflow-y-auto">
                  {sgdbError && <div className="px-1 text-xs text-red-400">{sgdbError}</div>}
                  {sgdbResults === null && !sgdbError && (
                    <div className="px-1 py-2 text-xs text-muted">Searching…</div>
                  )}
                  {sgdbResults?.map((g) => (
                    <div key={g.id}>
                      <div className="mb-1 px-1 text-xs font-medium text-slate-200">{g.name}</div>
                      {g.heroes.length === 0 ? (
                        <div className="px-1 text-[11px] text-faint">No hero art for this game.</div>
                      ) : (
                        <div className="flex gap-1.5 overflow-x-auto pb-1">
                          {g.heroes.map((u) => (
                            <button
                              key={u}
                              type="button"
                              onClick={() => setHeroUrl(u)}
                              title={`Use this hero (${u})`}
                              className={`flex-shrink-0 overflow-hidden rounded border transition hover:ring-1 hover:ring-accent ${
                                heroUrl === u ? "border-accent ring-1 ring-accent" : "border-line"
                              }`}
                            >
                              <img src={u} alt="" className="h-12 w-24 object-cover" loading="lazy" />
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <button
            onClick={save}
            disabled={saving || !name.trim()}
            className="w-full rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
          >
            {saving ? "Saving…" : series ? "Save" : "Create series"}
          </button>
        </div>
      </div>
    </div>
  );
}
