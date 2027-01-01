import { ArrowLeft } from "lucide-react";
import { useParams } from "react-router-dom";
import { QueryBoundary } from "../../components/QueryBoundary";
import { Surface } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { AchievementList } from "./AchievementList";
import { ChangeCoverModal } from "./ChangeCoverModal";
import { GameAchievementsToolbar } from "./GameAchievementsToolbar";
import { GameDetailHeader } from "./GameDetailHeader";
import { GameDetailSidebar } from "./GameDetailSidebar";
import { GameDetailStats } from "./GameDetailStats";
import { deriveGameDetailViewModel } from "./gameDetailViewModel";
import { useGameAchievements, useGameDetail } from "./hooks";
import { useGameDetailActions } from "./useGameDetailActions";
import { useGameDetailState } from "./useGameDetailState";

export function GameDetailPage() {
  const { id } = useParams();
  const gameId = Number(id);
  const { user } = useAuth();
  const detailQuery = useGameDetail(gameId);
  const achsQuery = useGameAchievements(gameId);
  const achsData = achsQuery.data;
  const { search, setSearch, status, setStatus, sort, setSort, visibleAchs } =
    useGameDetailState(gameId, achsData);
  const {
    goBack,
    refreshGuideLinks,
    refreshGuidesPending,
    importExophaseCatalog,
    importingCatalog,
    changingCover,
    openChangingCover,
    closeChangingCover,
    onCoverChanged,
  } = useGameDetailActions(gameId);

  return (
    <div>
      <button
        onClick={goBack}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted transition hover:text-slate-200"
      >
        <ArrowLeft size={15} /> Back
      </button>

      <QueryBoundary
        isPending={detailQuery.isPending}
        isError={detailQuery.isError}
        error={detailQuery.error}
        data={detailQuery.data}
        fallback="Game not found."
        loading={<div className="py-16 text-center text-muted">Loading…</div>}
        warningClassName="mb-3"
        renderError={(message) => (
          <div role="alert" className="py-16 text-center text-muted">{message}</div>
        )}
      >
        {(game) => {
          const { art, pct, storeUrl, storeUrlIsSearch, hltbParts } = deriveGameDetailViewModel(game);
          return (
            <>
              <Surface variant="glass" className="overflow-hidden shadow-2xl">
                <GameDetailHeader
                  game={game}
                  art={art}
                  storeUrl={storeUrl}
                  storeUrlIsSearch={storeUrlIsSearch}
                  onChangeArt={openChangingCover}
                />

                <GameDetailStats game={game} pct={pct} hltbParts={hltbParts} />

                {/* no separate progress bar here: the completion tile's ring already
                    shows the same percentage, so a second bar underneath said it twice */}

                {/* main content: achievements + sidebar */}
                <div className="grid grid-cols-1 gap-4 p-3 lg:grid-cols-[1fr_260px]">
                  <div className="min-w-0">
                    <GameAchievementsToolbar
                      search={search}
                      onSearchChange={setSearch}
                      status={status}
                      onStatusChange={setStatus}
                      sort={sort}
                      onSortChange={setSort}
                      canRefreshGuides={game.platform === "steam" || game.platform === "xbox"}
                      onRefreshGuides={refreshGuideLinks}
                      refreshing={refreshGuidesPending}
                      canImportCatalog={user.is_admin && game.platform === "xbox"}
                      onImportCatalog={importExophaseCatalog}
                      importing={importingCatalog}
                    />

                    <QueryBoundary
                      isPending={achsQuery.isPending}
                      isError={achsQuery.isError}
                      error={achsQuery.error}
                      data={achsQuery.data}
                      fallback="Couldn't load achievements."
                      className="py-10 text-center"
                      warningClassName="py-2 text-center"
                      loading={<div className="py-10 text-center text-muted">Loading achievements…</div>}
                    >
                      {(achs) => <AchievementList game={game} achs={achs} visibleAchs={visibleAchs} />}
                    </QueryBoundary>
                  </div>

                  <GameDetailSidebar game={game} hltbParts={hltbParts} />
                </div>
              </Surface>

              {changingCover && (
                <ChangeCoverModal
                  gameId={game.platform_game_id}
                  initialQuery={game.name}
                  onClose={closeChangingCover}
                  onChanged={onCoverChanged}
                />
              )}
            </>
          );
        }}
      </QueryBoundary>
    </div>
  );
}
