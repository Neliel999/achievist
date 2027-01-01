import { ImageDown } from "lucide-react";
import { Surface } from "../../components/ui";

export type CoversSectionProps = {
  refreshing: boolean;
  onRefresh: () => void;
};

export function CoversSection({ refreshing, onRefresh }: CoversSectionProps) {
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
          onClick={onRefresh}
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
