import { Crown, Medal } from "lucide-react";
import { MilestoneTrackCard } from "./MilestoneTrackCard";
import type { WidgetContext } from "./types";

/**
 * Both milestone tracks. Two cards rather than one so the achievement count
 * and the mastered-game count stay visually separate — they move at very
 * different speeds and used to share a single "milestones" bar.
 */
export function MilestonesWidget({ milestones }: WidgetContext) {
  if (!milestones) return null;
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <MilestoneTrackCard
        label="Achievement milestones"
        unit={(n) => (n === 1 ? "achievement" : "achievements")}
        icon={<Medal size={13} />}
        track={milestones.achievements}
      />
      <MilestoneTrackCard
        label="Mastered-game milestones"
        unit={(n) => (n === 1 ? "game mastered" : "games mastered")}
        icon={<Crown size={13} />}
        track={milestones.mastered}
      />
    </div>
  );
}
