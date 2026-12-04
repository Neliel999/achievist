import { Clock, Trash2, Trophy } from "lucide-react";
import type { SeriesGame } from "../../types";
import { fmtPlaytime, fmtDate } from "../../lib/format";
import { platformLabel } from "../../lib/platforms";
import { PlatformBadge } from "../../components/PlatformBadge";

export const ENTRY_TYPE_LABELS: Record<string, string> = {
  main: "Main",
  "spin-off": "Spin-off",
  remake: "Remake",
  collection: "Collection",
};

export function SeriesGameRow({
  game,
  onClick,
  onRemove,
  onToggleTag,
}: {
  game: SeriesGame;
  onClick?: () => void;
  onRemove?: () => void;
  // admin: render every tag as a toggle button (a game can carry several)
  onToggleTag?: (game: SeriesGame, tag: string) => void;
}) {
  const art = game.sgdb_cover_url || game.igdb_cover_url || game.icon_url || null;
  const pct = Math.round(game.completion_pct ?? 0);
  const playtime = fmtPlaytime(game.playtime_minutes);
  const played = fmtDate(game.last_played_at);
  const tags = onToggleTag ? Object.keys(ENTRY_TYPE_LABELS) : game.entry_types;

  return (
    <div className="flex w-full items-center gap-2 rounded-lg border border-line bg-ink-850 px-3 py-2 transition hover:border-ink-600 hover:bg-ink-800">
      <button onClick={onClick} className="flex min-w-0 flex-1 items-center gap-3 text-left">
        <div className="h-9 w-16 flex-shrink-0 overflow-hidden rounded bg-ink-900">
          {art ? (
            <img src={art} alt="" className="h-full w-full object-cover" loading="lazy" />
          ) : (
            <div className="flex h-full w-full items-center justify-center text-faint">
              <Trophy size={13} />
            </div>
          )}
        </div>

        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold text-slate-100">{game.name}</div>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-muted">
            <span className="inline-flex items-center gap-1">
              <Trophy size={11} className="text-faint" />
              {game.earned_achievements}/{game.total_achievements}
            </span>
            {playtime && (
              <span className="inline-flex items-center gap-1">
                <Clock size={11} className="text-faint" />
                {playtime}
              </span>
            )}
            {played && <span className="hidden text-faint sm:inline">{played}</span>}
          </div>
        </div>

        <div className="hidden w-40 items-center gap-2 md:flex">
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink-700">
            <div
              className={`h-full rounded-full ${pct >= 100 ? "bg-accent" : "bg-accent-soft"}`}
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>

        <span className="w-9 flex-shrink-0 text-right text-xs font-medium tabular-nums text-muted">{pct}%</span>

        {/* the deck strip, same as on a Game tab deck card: one badge per
            member platform row, with the console tag standing alone
            ("PS5", "PS4", …) and the per-platform completion alongside */}
        <span className="hidden flex-shrink-0 flex-wrap items-center gap-x-2 gap-y-1 text-[11px] font-semibold text-muted sm:flex">
          {game.members.length > 1 ? (
            game.members.map((m) => (
              <span
                key={m.platform_game_id}
                aria-label={`${platformLabel(m.platform)} ${Math.round(m.completion_pct ?? 0)}%`}
                className="inline-flex items-center gap-1"
              >
                <PlatformBadge platform={m.platform} console={m.psn_console} />
                {Math.round(m.completion_pct ?? 0)}%
              </span>
            ))
          ) : (
            <PlatformBadge
              platform={game.members[0]?.platform ?? game.platforms[0]}
              console={game.members[0]?.psn_console}
            />
          )}
        </span>
      </button>

      {/* tags sit outside the main button so admin toggle chips stay clickable */}
      <span className="flex flex-shrink-0 flex-wrap items-center gap-1">
        {tags.map((t) => {
          const label = ENTRY_TYPE_LABELS[t] ?? t;
          if (onToggleTag) {
            const active = game.entry_types.includes(t);
            return (
              <button
                key={t}
                onClick={(e) => {
                  e.stopPropagation();
                  onToggleTag(game, t);
                }}
                title={active ? `Remove tag ${label}` : `Add tag ${label}`}
                aria-pressed={active}
                className={`rounded-md border px-1.5 py-px text-[10px] font-medium transition ${
                  active
                    ? "border-accent/40 bg-accent/20 text-accent"
                    : "border-line bg-ink-900 text-faint hover:text-muted"
                }`}
              >
                {label}
              </button>
            );
          }
          return (
            <span
              key={t}
              className="rounded-md border border-accent/40 bg-accent/20 px-1.5 py-px text-[10px] font-medium text-accent"
            >
              {label}
            </span>
          );
        })}
      </span>

      {onRemove && (
        <button
          onClick={onRemove}
          title={`Remove ${game.name} from this series`}
          aria-label={`Remove ${game.name} from this series`}
          className="flex-shrink-0 rounded-lg p-1.5 text-faint transition hover:bg-ink-800 hover:text-red-400"
        >
          <Trash2 size={14} />
        </button>
      )}
    </div>
  );
}
