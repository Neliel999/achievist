import { useNavigate } from "react-router-dom";
import { Activity } from "lucide-react";
import { QueryBoundary } from "../../components/QueryBoundary";
import { Surface } from "../../components/ui";
import { useFamilyActivityFeed } from "../activity/hooks";
import { useLeaderboard, useSharedGames } from "./hooks";
import { useLeaderboardFilters, useSortedLeaderboardEntries } from "./useLeaderboardFilters";
import { useSharedGamesFilters } from "./useSharedGamesFilters";
import { ActivityFeedCard } from "./ActivityFeedCard";
import { LeaderboardToolbar } from "./LeaderboardToolbar";
import { LeaderboardRows } from "./LeaderboardRows";
import { SharedGamesToolbar } from "./SharedGamesToolbar";
import { SharedGamesGrid } from "./SharedGamesGrid";

export function LeaderboardPage() {
  const navigate = useNavigate();
  const {
    lbPlatform,
    setLbPlatform,
    lbWindow,
    setLbWindow,
    lbSort,
    setLbSort,
    lbParams,
  } = useLeaderboardFilters();

  const {
    data,
    error: leaderboardError,
    isError: leaderboardFailed,
    isPending: leaderboardPending,
  } = useLeaderboard(lbParams);
  const {
    data: gamesData,
    error: sharedGamesError,
    isError: sharedGamesFailed,
    isPending: sharedGamesPending,
  } = useSharedGames();
  // false: the app shell owns the feed's poller — a second interval here
  // would run an offset timer (refetchInterval is per-observer).
  const {
    data: activityFeed,
    isPending: activityPending,
    isError: activityFailed,
    error: activityError,
  } = useFamilyActivityFeed(false);

  const sortedEntries = useSortedLeaderboardEntries(data, lbSort);
  const {
    sgPlatform,
    setSgPlatform,
    sgSort,
    setSgSort,
    sgSearch,
    setSgSearch,
    availablePlatforms,
    filteredSharedGames,
  } = useSharedGamesFilters(gamesData);

  return (
    <div>
      <QueryBoundary
        isPending={activityPending}
        isError={activityFailed}
        error={activityError}
        data={activityFeed}
        fallback="Couldn't load recent activity."
        loading={null}
        warningClassName="py-1"
        renderError={(message) => (
          <Surface className="mb-8 p-4">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
              <Activity size={15} className="text-faint" /> Family Activity
            </div>
            <div role="alert" className="py-6 text-center text-sm text-red-400">
              {message}
            </div>
          </Surface>
        )}
      >
        {(events) => <ActivityFeedCard events={events} />}
      </QueryBoundary>

      <LeaderboardToolbar
        sort={lbSort}
        timeWindow={lbWindow}
        platform={lbPlatform}
        availablePlatforms={availablePlatforms}
        onSortChange={setLbSort}
        onWindowChange={setLbWindow}
        onPlatformChange={setLbPlatform}
      />

      <QueryBoundary
        isPending={leaderboardPending}
        isError={leaderboardFailed}
        error={leaderboardError}
        data={data}
        fallback="Couldn't load the leaderboard."
        className="py-8 text-center"
        loading={<div className="py-8 text-center text-muted">Loading…</div>}
        warningClassName="mb-3"
      >
        {(board) => (
          <LeaderboardRows entries={sortedEntries} highlight={lbSort} youShare={board.you_share} />
        )}
      </QueryBoundary>

      <SharedGamesToolbar
        search={sgSearch}
        sort={sgSort}
        platform={sgPlatform}
        availablePlatforms={availablePlatforms}
        onSearchChange={setSgSearch}
        onSortChange={setSgSort}
        onPlatformChange={setSgPlatform}
      />

      <QueryBoundary
        isPending={sharedGamesPending}
        isError={sharedGamesFailed}
        error={sharedGamesError}
        data={gamesData}
        fallback="Couldn't load shared games."
        className="py-8 text-center"
        loading={<div className="py-8 text-center text-muted">Loading…</div>}
        warningClassName="mb-3"
      >
        {(shared) => (
          <SharedGamesGrid
            games={filteredSharedGames}
            totalSharedGames={shared.games.length}
            onCompare={(g) => navigate(`/leaderboard/games/${g.platform_game_id}`)}
          />
        )}
      </QueryBoundary>
    </div>
  );
}
