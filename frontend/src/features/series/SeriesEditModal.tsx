import { useState } from "react";
import { X } from "lucide-react";
import { api } from "../../api";
import { useModal } from "../../lib/useModal";
import type { SeriesSummary } from "../../types";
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
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const { titleId, dialogProps } = useModal(onClose);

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
