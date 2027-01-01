import { Calendar, Clock, Coins, Timer, Trophy } from "lucide-react";
import type { GameDetail } from "../../types";
import { StatTile } from "../../components/ui";
import { fmtDate, fmtNum, fmtPlaytime } from "../../lib/format";
import type { HltbPart } from "./gameDetailViewModel";

export function GameDetailStats({
  game,
  pct,
  hltbParts,
}: {
  game: GameDetail;
  pct: number;
  hltbParts: HltbPart[];
}) {
  // Stat hero — the numbers this page exists to answer, at a size that can be
  // read straight off the header instead of being hunted for in a meta row or
  // the sidebar. The 200px floor wraps the row before the value text can
  // truncate: the ring + icon chip eat ~110px of a tile.
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-2 border-b border-line/50 px-4 pb-4">
      {fmtPlaytime(game.playtime_minutes) && (
        <StatTile
          label="Playtime"
          tone="accent"
          icon={<Clock size={18} />}
          value={fmtPlaytime(game.playtime_minutes)!}
        />
      )}
      <StatTile
        label="Completion"
        tone="good"
        icon={<Trophy size={18} />}
        value={`${game.earned_achievements}/${game.total_achievements}`}
        ringPct={pct}
        ringSize={44}
      />
      {hltbParts.length > 0 && (
        <StatTile
          label="Time to beat"
          tone="warn"
          icon={<Timer size={18} />}
          value={hltbParts[0][1]}
        />
      )}
      {game.total_points > 0 && (
        <StatTile
          label="Points"
          tone="accent"
          icon={<Coins size={18} />}
          value={fmtNum(game.total_points)}
        />
      )}
      {fmtDate(game.last_played_at) && (
        <StatTile
          label="Last played"
          tone="accent"
          icon={<Calendar size={18} />}
          value={fmtDate(game.last_played_at)!}
        />
      )}
    </div>
  );
}
