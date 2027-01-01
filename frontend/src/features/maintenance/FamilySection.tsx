import { QueryBoundary } from "../../components/QueryBoundary";
import { Trash2, UserPlus, Users } from "lucide-react";
import type { UserListItem } from "../../types";
import { Surface } from "../../components/ui";

export type FamilySectionProps = {
  users: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data: UserListItem[] | undefined;
  };
  creating: boolean;
  username: string;
  displayName: string;
  password: string;
  onUsernameChange: (value: string) => void;
  onDisplayNameChange: (value: string) => void;
  onPasswordChange: (value: string) => void;
  onAddUser: (e: React.FormEvent) => void;
  onRemove: (u: UserListItem) => void;
};

export function FamilySection({
  users,
  creating,
  username,
  displayName,
  password,
  onUsernameChange,
  onDisplayNameChange,
  onPasswordChange,
  onAddUser,
  onRemove,
}: FamilySectionProps) {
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
                    onClick={() => onRemove(u)}
                    className="inline-flex flex-shrink-0 items-center rounded-lg border border-line bg-ink-800 px-2 py-1 text-xs text-red-400 transition hover:bg-red-950/40"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              ))
            }
          </QueryBoundary>
        </div>

        <form onSubmit={onAddUser} className="grid gap-2 sm:grid-cols-3">
          <label className="sr-only" htmlFor="family-username">Username</label>
          <input
            id="family-username"
            autoComplete="username"
            value={username}
            onChange={(e) => onUsernameChange(e.target.value)}
            placeholder="Username"
            className="rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint focus:border-accent-soft"
          />
          <label className="sr-only" htmlFor="family-display-name">Display name (optional)</label>
          <input
            id="family-display-name"
            autoComplete="nickname"
            value={displayName}
            onChange={(e) => onDisplayNameChange(e.target.value)}
            placeholder="Display name (optional)"
            className="rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint focus:border-accent-soft"
          />
          <label className="sr-only" htmlFor="family-password">Password (8+ characters)</label>
          <input
            id="family-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => onPasswordChange(e.target.value)}
            placeholder="Password (8+ characters)"
            className="rounded-lg border border-line bg-ink-900 px-3 py-2 text-sm text-slate-100 outline-none placeholder:text-faint focus:border-accent-soft"
          />
          <button
            type="submit"
            disabled={creating || !username.trim() || password.length < 8}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-accent/90 disabled:opacity-50 sm:col-span-3"
          >
            <UserPlus size={15} />
            {creating ? "Creating…" : "Add family member"}
          </button>
        </form>
      </Surface>
    </div>
  );
}
