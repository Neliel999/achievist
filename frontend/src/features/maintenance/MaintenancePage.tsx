import { useState } from "react";
import { QueryBoundary } from "../../components/QueryBoundary";
import {
  Copy,
  DatabaseBackup,
  Download,
  Clock,
  ImageDown,
  RefreshCw,
  ScrollText,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import type { DiagnosticsLogLine, UserListItem } from "../../types";
import { fmtBytes, fmtRelative } from "../../lib/format";
import { useToast } from "../../lib/toast";
import { Surface } from "../../components/ui";
import {
  useBackups,
  useCopyDiagnostics,
  useCreateBackup,
  useCreateUser,
  useCoverRefresh,
  useDeleteBackup,
  useDeleteUser,
  useDiagnostics,
  useDiagnosticsLogs,
  useHltbRefresh,
  useUsers,
} from "./hooks";

/** One buffered log line, as shown and as bundled by "Copy diagnostics". */
function fmtLogLine(line: DiagnosticsLogLine): string {
  return `${line.time} ${line.level.padEnd(8)} ${line.logger}: ${line.message}`;
}

const LOG_PRE_CLASS =
  "mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-ink-900/70 p-3 text-[11px] leading-relaxed text-slate-300";

/**
 * Every section here acts on the whole install, not on one person: the cover
 * and time-to-beat jobs rewrite rows in everyone's library, and the cover one
 * says so — it overwrites manually chosen art. So the page is admin-only, and
 * Nav hides the tab for everyone else. Personal export moved to the profile
 * modal, where it belongs. Keep it that way: anything user-scoped that lands
 * here becomes invisible to the people it is for.
 */
export function MaintenancePage() {
  return (
    <div>
      <div className="mb-2 text-lg font-semibold text-slate-100">Maintenance</div>
      <p className="mb-5 text-sm text-muted">
        App-wide background jobs: database backups and enrichment (cover art, time-to-beat). These
        affect every account in this install.
      </p>

      <FamilySection />
      <CoversSection />
      <HltbSection />
      <BackupsSection />
      <DiagnosticsSection />
    </div>
  );
}

function FamilySection() {
  const users = useUsers();
  const createUser = useCreateUser();
  const deleteUser = useDeleteUser();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const toast = useToast();

  function addUser(e: React.FormEvent) {
    e.preventDefault();
    const submitted = username.trim();
    createUser.mutate(
      { username: submitted, password, display_name: displayName.trim() || undefined },
      {
        onSuccess: () => {
          toast.success(`${submitted} can now log in`);
          setUsername("");
          setPassword("");
          setDisplayName("");
        },
        onError: (err) => toast.error(String(err instanceof Error ? err.message : err)),
      },
    );
  }

  function remove(u: UserListItem) {
    if (!confirm(`Delete ${u.username}'s account? Their games, achievements, and connected accounts go with it.`)) return;
    deleteUser.mutate(u.id, {
      onSuccess: () => toast.success(`${u.username} deleted`),
      onError: (err) => toast.error(String(err instanceof Error ? err.message : err)),
    });
  }

  return (
    <div className="mb-8">
      <div className="mb-2 text-base font-semibold text-slate-100">Family Accounts</div>
      <p className="mb-3 text-sm text-muted">
        Each person gets their own login and their own separate library — accounts they connect
        aren't shared with anyone else.
      </p>

      <Surface className="p-4">
        <div className="mb-4 space-y-2">
          <QueryBoundary
            isPending={users.isPending}
            isError={users.isError}
            error={users.error}
            data={users.data}
            fallback="Could not load family accounts."
            loading={<div className="text-sm text-faint">Loading…</div>}
          >
            {(members) =>
              members.map((u) => (
                <div key={u.id} className="flex items-center justify-between gap-3 rounded-lg bg-ink-900/50 px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Users size={14} className="flex-shrink-0 text-faint" />
                    <span className="truncate text-sm text-slate-200">{u.display_name || u.username}</span>
                    {u.is_admin && (
                      <span className="rounded-md bg-accent/20 px-1.5 py-0.5 text-[10px] font-semibold text-accent">
                        Admin
                      </span>
                    )}
                  </div>
                  <button
                    aria-label={`Remove ${u.display_name || u.username}`}
                    onClick={() => remove(u)}
                    className="inline-flex flex-shrink-0 items-center rounded-lg border border-line bg-ink-800 px-2 py-1 text-xs text-red-400 transition hover:bg-red-950/40"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              ))
            }
          </QueryBoundary>
        </div>

        <form onSubmit={addUser} className="grid gap-2 sm:grid-cols-3">
          <label className="sr-only" htmlFor="family-username">Username</label>
          <input
            id="family-username"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Username"
            className="rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint focus:border-accent-soft"
          />
          <label className="sr-only" htmlFor="family-display-name">Display name (optional)</label>
          <input
            id="family-display-name"
            autoComplete="nickname"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="Display name (optional)"
            className="rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint focus:border-accent-soft"
          />
          <label className="sr-only" htmlFor="family-password">Password (8+ characters)</label>
          <input
            id="family-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password (8+ characters)"
            className="rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint focus:border-accent-soft"
          />
          <button
            type="submit"
            disabled={createUser.isPending || !username.trim() || password.length < 8}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50 sm:col-span-3"
          >
            <UserPlus size={15} />
            {createUser.isPending ? "Creating…" : "Add family member"}
          </button>
        </form>
      </Surface>
    </div>
  );
}

function HltbSection() {
  const [refreshing, setRefreshing] = useState(false);
  const hltbRefresh = useHltbRefresh();
  const toast = useToast();

  function refreshHltb() {
    setRefreshing(true);
    hltbRefresh.mutate(undefined, {
      onSuccess: () =>
        toast.info("Time-to-beat refresh started — this can take a few minutes for a large library."),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      onSettled: () => setTimeout(() => setRefreshing(false), 1500),
    });
  }

  return (
    <div className="mb-8">
      <div className="mb-2 text-base font-semibold text-slate-100">Time to Beat</div>
      <p className="mb-3 text-sm text-muted">
        Re-fetch every game's HowLongToBeat data from scratch. Useful after a name-matching fix, or
        if a batch of games show no time-to-beat despite having one on HowLongToBeat.com.
      </p>
      <Surface className="p-4">
        <button
          onClick={refreshHltb}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
        >
          <Clock size={15} className={refreshing ? "animate-pulse" : ""} />
          {refreshing ? "Starting…" : "Refresh time to beat"}
        </button>
      </Surface>
    </div>
  );
}

function CoversSection() {
  const [refreshing, setRefreshing] = useState(false);
  const coverRefresh = useCoverRefresh();
  const toast = useToast();

  function refreshCovers() {
    setRefreshing(true);
    coverRefresh.mutate(undefined, {
      onSuccess: () => toast.info("Cover refresh started — this can take a few minutes for a large library."),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      onSettled: () => setTimeout(() => setRefreshing(false), 1500),
    });
  }

  return (
    <div className="mb-8">
      <div className="mb-2 text-base font-semibold text-slate-100">Cover Art</div>
      <p className="mb-3 text-sm text-muted">
        Re-fetch every game's cover art from SteamGridDB from scratch — useful after a change to
        which art is preferred, or if a batch of covers still look wrong. Games with a manually
        chosen cover (via Change Cover on a game's detail page) get overwritten too.
      </p>
      <Surface className="p-4">
        <button
          onClick={refreshCovers}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
        >
          <ImageDown size={15} className={refreshing ? "animate-pulse" : ""} />
          {refreshing ? "Starting…" : "Refresh all covers"}
        </button>
      </Surface>
    </div>
  );
}

function BackupsSection() {
  const backupsQuery = useBackups();
  const createBackup = useCreateBackup();
  const deleteBackup = useDeleteBackup();
  const toast = useToast();
  const backups = backupsQuery.data;
  const keepCount = backups?.keep_count ?? 14;
  const intervalHours = backups?.interval_hours ?? 24;

  function createNow() {
    createBackup.mutate(undefined, {
      onSuccess: () => toast.success("Backup created"),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
    });
  }

  function remove(filename: string) {
    if (!confirm(`Delete backup ${filename}?`)) return;
    deleteBackup.mutate(filename, {
      onSuccess: () => toast.success("Backup deleted"),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
    });
  }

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
          onClick={createNow}
          disabled={createBackup.isPending}
          className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
        >
          <DatabaseBackup size={15} className={createBackup.isPending ? "animate-pulse" : ""} />
          {createBackup.isPending ? "Creating…" : "Create backup now"}
        </button>

        <div className="mt-4 divide-y divide-line">
          <QueryBoundary
            isPending={backupsQuery.isPending}
            isError={backupsQuery.isError}
            error={backupsQuery.error}
            data={backupsQuery.data}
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
                        onClick={() => remove(b.filename)}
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

/**
 * The server's own tail of its log. Admin-only like everything else here, and
 * read-only: the endpoint scrubs configured secrets before answering, so this
 * bundle is safe to paste into a bug report. Kept deliberately plain — the
 * value is the text, not the chrome.
 */
function DiagnosticsSection() {
  const [level, setLevel] = useState("WARNING");
  const info = useDiagnostics();
  const logs = useDiagnosticsLogs(level);
  const copy = useCopyDiagnostics();
  const toast = useToast();
  const loading = info.isFetching || logs.isFetching;

  function refresh() {
    void info.refetch();
    void logs.refetch();
  }

  function copyDiagnostics() {
    // Same level as the panel shows, so the copied bundle matches what the
    // admin is looking at.
    copy.mutate(
      { level, info: info.data ?? null },
      {
        onSuccess: (warning) => {
          if (warning) toast.error(warning);
          else toast.success("Diagnostics copied — paste them into the report");
        },
        onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      },
    );
  }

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
            onClick={refresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50"
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
            {loading ? "Loading…" : "Refresh"}
          </button>

          <select
            value={level}
            onChange={(e) => setLevel(e.target.value)}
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
            onClick={copyDiagnostics}
            disabled={copy.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm font-medium text-slate-200 transition hover:bg-ink-700 disabled:opacity-50"
          >
            <Copy size={15} />
            {copy.isPending ? "Copying…" : "Copy diagnostics"}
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
