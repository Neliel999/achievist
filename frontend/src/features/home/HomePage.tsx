import { useNavigate } from "react-router-dom";
import { motion } from "motion/react";
import { Gamepad2 } from "lucide-react";
import { QueryBoundary } from "../../components/QueryBoundary";
import { FADE_UP, usePageTransition } from "../../lib/motion";
import { Button, SectionHeading, Surface } from "../../components/ui";
import { useAccounts } from "../accounts/hooks";
import { useChaseList, useMilestones, useQuickWins } from "./hooks";
import { ChaseListCard } from "./ChaseListCard";
import { MilestoneTracks } from "./MilestoneTracks";
import { QuickWinsCard } from "./QuickWinsCard";

/**
 * The forward-looking half of the app: what to play next, what's nearly done,
 * and which landmarks you just passed. These panels started out bolted onto
 * the Statistics page, which turned out to be the wrong home for them —
 * Statistics is where you go to look back, not to decide what to do next.
 */
export function HomePage() {
  const pageTrans = usePageTransition();
  const accountsQuery = useAccounts();
  const milestonesQuery = useMilestones();
  const quickWinsQuery = useQuickWins();
  const chaseQuery = useChaseList();
  const navigate = useNavigate();
  const openGame = (platformGameId: number) => navigate(`/games/${platformGameId}`);

  const accounts = accountsQuery.data;
  const milestones = milestonesQuery.data;
  const quickWins = quickWinsQuery.data;
  const chaseList = chaseQuery.data;
  const nothingTracked =
    milestonesQuery.isSuccess &&
    quickWinsQuery.isSuccess &&
    chaseQuery.isSuccess &&
    (quickWins?.length ?? 0) === 0 &&
    (chaseList?.length ?? 0) === 0 &&
    !milestones?.achievements.reached.length &&
    !milestones?.mastered.reached.length;

  return (
    <QueryBoundary
      isPending={
        accountsQuery.isPending ||
        milestonesQuery.isPending ||
        quickWinsQuery.isPending ||
        chaseQuery.isPending
      }
      isError={accountsQuery.isError}
      error={accountsQuery.error}
      data={accounts}
      fallback="Could not load accounts"
      loading={<div className="py-16 text-center text-muted">Loading…</div>}
      renderError={(message) => (
        <Surface role="alert" className="p-6 text-center">
          <div className="text-sm font-semibold text-slate-200">Could not load accounts</div>
          <p className="mt-1 break-words text-xs text-muted">{message}</p>
          <Button variant="ghost" className="mt-4" onClick={() => void accountsQuery.refetch()}>
            Retry
          </Button>
        </Surface>
      )}
    >
      {(accountList) =>
        accountList.length === 0 ? (
          <div className="py-16 text-center">
            <Gamepad2 size={32} className="mx-auto mb-3 text-faint" />
            <div className="text-muted">No accounts connected yet.</div>
            <div className="mt-1 text-sm text-faint">Head to the Accounts tab to connect a platform.</div>
          </div>
        ) : (
          <div className="space-y-6">
            <motion.div {...FADE_UP} transition={pageTrans}>
              <SectionHeading as="h1" size="lg" gradient>
                Welcome back
              </SectionHeading>
              <p className="mt-1 text-sm text-muted">
                What to play next, what's nearly done, and what just landed.
              </p>
            </motion.div>

            <QueryBoundary
              isPending={milestonesQuery.isPending}
              isError={milestonesQuery.isError}
              error={milestonesQuery.error}
              data={milestones}
              fallback="Could not load milestones"
              className="p-4"
              warningClassName="mb-3"
            >
              {(milestonesData) => (
                <MilestoneTracks
                  milestones={milestonesData}
                  onOpenAchievements={() => navigate("/achievements")}
                />
              )}
            </QueryBoundary>

            {nothingTracked && (
              <Surface className="p-4 text-sm text-muted">
                Nothing synced yet — hit <span className="font-medium text-slate-200">Sync all</span> to pull in your
                library, and this page will fill up with what to play next.
              </Surface>
            )}

            <QueryBoundary
              isPending={quickWinsQuery.isPending}
              isError={quickWinsQuery.isError}
              error={quickWinsQuery.error}
              data={quickWins}
              fallback="Could not load quick wins"
              className="p-4"
              warningClassName="mb-3"
            >
              {(quickWinItems) =>
                quickWinItems.length > 0 ? (
                  <QuickWinsCard items={quickWinItems} onOpenGame={openGame} />
                ) : null
              }
            </QueryBoundary>

            <QueryBoundary
              isPending={chaseQuery.isPending}
              isError={chaseQuery.isError}
              error={chaseQuery.error}
              data={chaseList}
              fallback="Could not load chase list"
              className="p-4"
              warningClassName="mb-3"
            >
              {(chaseItems) =>
                chaseItems.length > 0 ? (
                  <ChaseListCard
                    items={chaseItems}
                    onOpenGame={openGame}
                    onSeeRarestLocked={() => navigate("/achievements?unlocked=false&sort=rarity")}
                  />
                ) : null
              }
            </QueryBoundary>
          </div>
        )
      }
    </QueryBoundary>
  );
}
