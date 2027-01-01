import { Copy, RefreshCw, ScrollText } from "lucide-react";
import { QueryBoundary } from "../../components/QueryBoundary";
import { Surface } from "../../components/ui";
import type { Diagnostics, DiagnosticsLogs } from "../../types";
import { LOG_PRE_CLASS, fmtLogLine } from "./diagnosticsFormat";

export type DiagnosticsSectionProps = {
  level: string;
  onLevelChange: (value: string) => void;
  info: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data: Diagnostics | undefined;
  };
  logs: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data: DiagnosticsLogs | undefined;
  };
  loading: boolean;
  copying: boolean;
  onRefresh: () => void;
  onCopyDiagnostics: () => void;
};

/**
 * The server's own tail of its log. Admin-only like everything else here, and
 * read-only: the endpoint scrubs configured secrets before answering, so this
 * bundle is safe to paste into a bug report. Kept deliberately plain — the
 * value is the text, not the chrome.
 */
export function DiagnosticsSection({
  level,
  onLevelChange,
  info,
  logs,
  loading,
  copying,
  onRefresh,
  onCopyDiagnostics,
}: DiagnosticsSectionProps) {
  return (
    <div className="mb-8">
      <div className="mb-2 text-base font-semibold text-slate-100">Diagnostics</div>
      <p className="mb-3 text-sm text-muted">
        The server's most recent log lines, kept in memory so a failure can be reported without
        reaching the container log. Secret values are stripped before they leave the server; the
        copy button bundles them with the version and browser details.
      </p>

      <Surface className="p-4">
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
            {loading ? "Loading…" : "Refresh"}
          </button>

          <select
            value={level}
            onChange={(e) => onLevelChange(e.target.value)}
            aria-label="Minimum log level"
            className="rounded-lg border border-line bg-ink-900 px-2.5 py-2 text-sm text-slate-200 outline-none focus:border-accent-soft"
          >
            {["DEBUG", "INFO", "WARNING", "ERROR"].map((l) => (
              <option key={l} value={l}>
                {l}+
              </option>
            ))}
          </select>

          <button
            onClick={onCopyDiagnostics}
            disabled={copying}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm font-medium text-slate-200 transition hover:bg-ink-700 disabled:opacity-50"
          >
            <Copy size={15} />
            {copying ? "Copying…" : "Copy diagnostics"}
          </button>

          {info.data && (
            <span className="ml-auto inline-flex items-center gap-1.5 text-xs text-faint">
              <ScrollText size={13} />
              v{info.data.version} · python {info.data.python} · {info.data.log_buffer_size}/
              {info.data.log_buffer_capacity} lines
            </span>
          )}
        </div>

        {/* The version chip above renders whenever info has data; this owns
            only the error/warning slot beneath the toolbar. */}
        <QueryBoundary
          isPending={info.isPending}
          isError={info.isError}
          error={info.error}
          data={info.data}
          fallback="Could not load diagnostics."
          className="mt-3"
          warningClassName="mt-3"
          loading={null}
        >
          {() => null}
        </QueryBoundary>

        <QueryBoundary
          isPending={logs.isPending}
          isError={logs.isError}
          error={logs.error}
          data={logs.data}
          fallback="Could not load diagnostics logs."
          className="mt-3"
          warningClassName="mt-2"
          loading={<pre className={LOG_PRE_CLASS}>Loading…</pre>}
        >
          {(logsData) => (
            <pre className={LOG_PRE_CLASS}>
              {logsData.lines.length === 0
                ? `Nothing logged at ${level} or above yet.`
                : logsData.lines.map(fmtLogLine).join("\n")}
            </pre>
          )}
        </QueryBoundary>
      </Surface>
    </div>
  );
}
