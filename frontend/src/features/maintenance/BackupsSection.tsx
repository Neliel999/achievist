import { DatabaseBackup, Download, Trash2 } from "lucide-react";
import { QueryBoundary } from "../../components/QueryBoundary";
import { Surface } from "../../components/ui";
import type { BackupsResponse } from "../../types";
import { fmtBytes, fmtRelative } from "../../lib/format";

export type BackupsSectionProps = {
  backups: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data: BackupsResponse | undefined;
  };
  keepCount: number;
  intervalHours: number;
  creating: boolean;
  onCreateNow: () => void;
  onRemove: (filename: string) => void;
};

export function BackupsSection({
  backups,
  keepCount,
  intervalHours,
  creating,
  onCreateNow,
  onRemove,
}: BackupsSectionProps) {
  return (
    <div className="mb-8">
      <div className="mb-2 text-base font-semibold text-slate-100">Backups</div>
      <p className="mb-3 text-sm text-muted">
        A full database dump runs automatically every {intervalHours}h, keeping the most recent{" "}
        {keepCount}. Backups include connected-account credentials — keep downloaded files
        somewhere safe.
      </p>

      <Surface className="p-4">
        <button
          onClick={onCreateNow}
          disabled={creating}
          className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
        >
          <DatabaseBackup size={15} className={creating ? "animate-pulse" : ""} />
          {creating ? "Creating…" : "Create backup now"}
        </button>

        <div className="mt-4 divide-y divide-line">
          <QueryBoundary
            isPending={backups.isPending}
            isError={backups.isError}
            error={backups.error}
            data={backups.data}
            fallback="Could not load backups."
            className="py-2"
            warningClassName="py-2"
            loading={<div className="py-2 text-sm text-faint">Loading…</div>}
          >
            {(data) =>
              data.backups.length === 0 ? (
                <div className="py-2 text-sm text-faint">No backups yet.</div>
              ) : (
                data.backups.map((b) => (
                  <div key={b.filename} className="flex items-center justify-between gap-3 py-2.5">
                    <div className="min-w-0">
                      <div className="truncate text-sm text-slate-200">{b.filename}</div>
                      <div className="text-xs text-faint">
                        {fmtRelative(b.created_at)} · {fmtBytes(b.size_bytes)}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <a
                        href={`/api/backups/${encodeURIComponent(b.filename)}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-ink-700"
                        download
                      >
                        <Download size={13} />
                        Download
                      </a>
                      <button
                        onClick={() => onRemove(b.filename)}
                        className="inline-flex items-center rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs text-red-400 transition hover:bg-red-950/40"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                ))
              )
            }
          </QueryBoundary>
        </div>
      </Surface>
    </div>
  );
}
