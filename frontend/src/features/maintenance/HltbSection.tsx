import { Clock } from "lucide-react";
import { Surface } from "../../components/ui";

export type HltbSectionProps = {
  refreshing: boolean;
  onRefresh: () => void;
};

export function HltbSection({ refreshing, onRefresh }: HltbSectionProps) {
  return (
    <div className="mb-8">
      <div className="mb-2 text-base font-semibold text-slate-100">Time to Beat</div>
      <p className="mb-3 text-sm text-muted">
        Re-fetch every game's HowLongToBeat data from scratch. Useful after a name-matching fix, or
        if a batch of games show no time-to-beat despite having one on HowLongToBeat.com.
      </p>
      <Surface className="p-4">
        <button
          onClick={onRefresh}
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
