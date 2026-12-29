import { useState } from "react";
import { RefreshCw, Trash2, Plus, CheckCircle2, AlertCircle } from "lucide-react";
import { QueryBoundary } from "../../components/QueryBoundary";
import type { Account, PlatformSchema } from "../../types";
import { platformLabel } from "../../lib/platforms";
import { fmtRelative } from "../../lib/format";
import { ConnectModal } from "./ConnectModal";
import {
  useAccounts,
  useDisconnectAccount,
  usePlatforms,
  useSyncAccount,
} from "./hooks";
import { AccountCardSkeleton } from "../../components/Skeleton";
import { useToast } from "../../lib/toast";
import { Surface } from "../../components/ui";

export function AccountsPage() {
  const [connecting, setConnecting] = useState<PlatformSchema | null>(null);
  const [editingAccount, setEditingAccount] = useState<Account | undefined>(undefined);
  const [syncing, setSyncing] = useState<number | null>(null);
  const toast = useToast();
  const accountsQuery = useAccounts();
  const platformsQuery = usePlatforms();
  const disconnectAccount = useDisconnectAccount();
  const syncAccount = useSyncAccount();

  const accounts = accountsQuery.data;
  const platforms = platformsQuery.data;
  const loaded =
    accounts !== undefined && platforms !== undefined ? { accounts, platforms } : undefined;

  function disconnect(id: number, label: string) {
    if (!confirm("Disconnect this account? Its synced games and achievements will be removed.")) return;
    disconnectAccount.mutate(id, {
      onSuccess: () => toast.success(`${label} disconnected`),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
    });
  }

  function syncOne(id: number, label: string) {
    setSyncing(id);
    syncAccount.mutate(id, {
      onSuccess: () => toast.info(`Syncing ${label}…`),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      onSettled: () => setTimeout(() => setSyncing(null), 1500),
    });
  }

  return (
    <div>
      <div className="mb-2 text-lg font-semibold text-slate-100">Gaming Accounts</div>
      <p className="mb-5 text-sm text-muted">Connect and manage the platforms you sync achievements from.</p>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <QueryBoundary
          isPending={accountsQuery.isPending || platformsQuery.isPending}
          isError={accountsQuery.isError || platformsQuery.isError}
          error={accountsQuery.error ?? platformsQuery.error}
          data={loaded}
          fallback="Failed to load accounts."
          loading={Array.from({ length: 6 }).map((_, i) => <AccountCardSkeleton key={i} />)}
          renderError={(message) => (
            <Surface role="alert" className="p-4 text-sm text-red-400">
              {message}
            </Surface>
          )}
        >
          {({ accounts, platforms }) => {
            const byPlatform = new Map(accounts.map((a) => [a.platform, a]));
            return (
          <>
            {platforms.map((schema) => {
          const acct = byPlatform.get(schema.key);
          return (
            <Surface  key={schema.key} className="p-4">
              <div className="flex items-center justify-between">
                <div className="font-semibold text-slate-100">{platformLabel(schema.key)}</div>
                {acct ? (
                  acct.status === "error" ? (
                    <span className="inline-flex items-center gap-1 text-xs text-red-400">
                      <AlertCircle size={13} /> Error
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-xs text-good">
                      <CheckCircle2 size={13} /> Connected
                    </span>
                  )
                ) : (
                  <span className="text-xs text-faint">Not connected</span>
                )}
              </div>

              {acct ? (
                <>
                  <div className="mt-3 text-sm text-slate-300">{acct.display_name || acct.external_id}</div>
                  <div className="mt-0.5 text-xs text-faint">
                    Synced {fmtRelative(acct.last_synced_at)}
                  </div>
                  {acct.status === "error" && acct.last_error && (
                    <div className="mt-2 truncate text-xs text-red-400" title={acct.last_error}>
                      {acct.last_error}
                    </div>
                  )}
                  <div className="mt-3 flex gap-2">
                    <button
                      onClick={() => syncOne(acct.id, platformLabel(schema.key))}
                      disabled={syncing === acct.id}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-ink-700 disabled:opacity-50"
                    >
                      <RefreshCw size={13} className={syncing === acct.id ? "animate-spin" : ""} />
                      Sync
                    </button>
                    <button
                      onClick={() => {
                        setEditingAccount(acct);
                        setConnecting(schema);
                      }}
                      className="rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-ink-700"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => disconnect(acct.id, platformLabel(schema.key))}
                      aria-label={`Disconnect ${platformLabel(schema.key)} account`}
                      className="ml-auto inline-flex items-center rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs text-red-400 transition hover:bg-red-950/40"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </>
              ) : (
                <button
                  onClick={() => {
                    setEditingAccount(undefined);
                    setConnecting(schema);
                  }}
                  className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90"
                >
                  <Plus size={15} /> Connect
                </button>
              )}
            </Surface>
          );
            })}
          </>
            );
          }}
        </QueryBoundary>
      </div>

      {connecting && (
        <ConnectModal
          schema={connecting}
          account={editingAccount}
          onClose={() => {
            setConnecting(null);
            setEditingAccount(undefined);
          }}
          onConnected={() => {
            const label = platformLabel(connecting.key);
            setConnecting(null);
            setEditingAccount(undefined);
            toast.success(`${label} connected`);
          }}
        />
      )}
    </div>
  );
}
