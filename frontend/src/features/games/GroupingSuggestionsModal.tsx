import { useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { api } from "../../api";
import type { GroupingSuggestion } from "../../types";
import { useToast } from "../../lib/toast";
import { useModal } from "../../lib/useModal";
import { PlatformBadge } from "../../components/PlatformBadge.tsx";
import { Surface } from "../../components/ui";

const BUTTON =
  "rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:opacity-50";

/**
 * Entries the backend thinks are the same game, each cluster offered for a
 * one-click Group or a Dismiss (remembered per user). Nothing here groups
 * anything on its own.
 */
export function GroupingSuggestionsModal({
  suggestions,
  onClose,
  onGrouped,
  onDismissed,
}: {
  suggestions: GroupingSuggestion[];
  onClose: () => void;
  onGrouped: () => void;
  onDismissed: () => void;
}) {
  const [busy, setBusy] = useState<number | null>(null);
  const toast = useToast();
  const { titleId, dialogProps } = useModal(onClose);

  const ids = (s: GroupingSuggestion) => s.games.map((g) => g.platform_game_id);

  async function group(index: number) {
    setBusy(index);
    try {
      await api.groupGames(ids(suggestions[index]));
      toast.success(`Grouped ${suggestions[index].games.length} games`);
      onGrouped();
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function dismiss(index: number) {
    setBusy(index);
    try {
      await api.dismissGroupingSuggestion(ids(suggestions[index]));
      onDismissed();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  // Portaled to <body>: <main> carries a transform during page transitions,
  // which would otherwise trap this fixed overlay inside <main>'s box.
  return createPortal(
    <div
      className="fixed inset-0 z-[60] flex items-start justify-center overflow-y-auto bg-black/70 p-4"
      onClick={(e) => {
        e.stopPropagation();
        onClose();
      }}
    >
      <Surface 
        {...dialogProps} className="my-8 w-full max-w-2xl shadow-2xl" onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-line p-4">
          <h2 id={titleId} className="text-base font-semibold text-slate-100">
            Grouping suggestions
          </h2>
          <button
            onClick={onClose}
            aria-label="Close grouping suggestions"
            className="rounded-lg p-1.5 text-muted transition hover:bg-ink-800 hover:text-slate-200"
          >
            <X size={18} />
          </button>
        </div>

        <div className="max-h-[70vh] overflow-y-auto p-4">
          {suggestions.length === 0 ? (
            <p className="text-sm text-muted">No grouping suggestions.</p>
          ) : (
            <ul className="space-y-3">
              {suggestions.map((s, i) => (
                <li
                  key={ids(s).join("-")}
                  className="flex flex-wrap items-center gap-3 rounded-lg border border-line bg-ink-800/60 p-3"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-semibold text-slate-100">
                      {s.games[0].name}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                      {s.games.map((g) => (
                        <span key={g.platform_game_id} className="inline-flex items-center gap-1.5">
                          <PlatformBadge platform={g.platform} console={g.psn_console} />
                          <span className="max-w-48 truncate">{g.name}</span>
                          {Math.round(g.completion_pct)}%
                        </span>
                      ))}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => group(i)}
                      className={`${BUTTON} bg-accent/20 text-accent hover:bg-accent/30`}
                    >
                      Group
                    </button>
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => dismiss(i)}
                      className={`${BUTTON} text-muted hover:bg-ink-700 hover:text-slate-200`}
                    >
                      Dismiss
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Surface>
    </div>,
    document.body,
  );
}
