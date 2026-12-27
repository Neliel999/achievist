import { motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Trophy, Clock, Calendar, Coins, ExternalLink, Lock, ImageUp, Search, RefreshCw, DownloadCloud, Timer } from "lucide-react";
import { ApiError } from "../../api";
import { CachedDataWarning } from "../../components/QueryState";
import type { ImportExophaseCatalogResponse } from "../../types";
import { fmtPlaytime, fmtDate, fmtNum, fmtHours } from "../../lib/format";
import { PlatformBadge } from "../../components/PlatformBadge";
import { PLATFORM_META } from "../../lib/platforms";
import { RARITY_TIER_CLASS, RARITY_TIER_HEX, rarityTier } from "../../lib/rarity";
import { gameDirectUrl, guideSearchUrl } from "../../lib/guideLink";
import { GuideLink } from "../../components/GuideLink";
import { ChangeCoverModal } from "./ChangeCoverModal";
import { BUTTON_SKINS, Button, RarityBar, StatTile, Surface } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { bannerArt } from "../../lib/art";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import {
  useGameAchievements,
  useGameDetail,
  useImportExophaseCatalog,
  useRefreshGuideLinks,
} from "./hooks";

type StatusFilter = "all" | "unlocked" | "locked";
type SortKey = "default" | "name" | "rarity" | "points" | "unlocked_at";

const SORTS: { key: SortKey; label: string }[] = [
  { key: "default", label: "Default" },
  { key: "rarity", label: "Rarity (rarest first)" },
  { key: "points", label: "Points (highest first)" },
  { key: "name", label: "Name (A-Z)" },
  { key: "unlocked_at", label: "Unlock date (most recent)" },
];

export function GameDetailPage() {
  const { id } = useParams();
  const gameId = Number(id);
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const detailQuery = useGameDetail(gameId);
  const achsQuery = useGameAchievements(gameId);
  const refreshGuides = useRefreshGuideLinks(gameId);
  const importCatalog = useImportExophaseCatalog(gameId);
  const game = detailQuery.data;
  const achs = achsQuery.data;
  const [changingCover, setChangingCover] = useState(false);

  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [sort, setSort] = useState<SortKey>("default");
  const [importingCatalog, setImportingCatalog] = useState(false);

  useEffect(() => {
    setSearch("");
    setStatus("all");
    setSort("default");
  }, [gameId]);

  const detailError = detailQuery.error
    ? detailQuery.error instanceof ApiError
      ? detailQuery.error.message
      : "Game not found."
    : null;
  const achievementsError = achsQuery.error
    ? achsQuery.error instanceof ApiError
      ? achsQuery.error.message
      : "Couldn't load achievements."
    : null;

  // The full-page art backdrop is NOT rendered here anymore — it lives in
  // the shell-level RouteBackdrop, which cross-fades between games and frees
  // <main> from the no-transform constraint. bannerArt below is only for the
  // header thumbnail.

  async function refreshGuideLinks() {
    try {
      await refreshGuides.mutateAsync();
    } catch {
      /* best-effort — leave whatever links were already there */
    }
  }

  async function importExophaseCatalog() {
    setImportingCatalog(true);
    try {
      // Failures arrive as a thrown ApiError carrying the server's `detail`
      // message, not as an `error` field on a 200 body. Only the 404
      // no-match case prompts for an alt title; anything else alerts below.
      let result: ImportExophaseCatalogResponse | Error | null = await importCatalog
        .mutateAsync(undefined)
        .catch((e: unknown) => e as Error);
      if (result instanceof ApiError && result.status === 404) {
        const altTitle = window.prompt(
          `${result.message}\n\nEnter the game's exact title as listed on exophase.com, or cancel to give up:`,
        );
        if (altTitle) {
          // A failed retry throws and lands in the outer catch below.
          result = await importCatalog.mutateAsync(altTitle);
        } else {
          result = null; // cancelled — give up quietly
        }
      }
      if (result instanceof Error) throw result;
      if (result) {
        window.alert(
          result.achievements_created
            ? `Imported ${result.achievements_created} achievement(s) from "${result.game_name}".`
            : `Found ${result.awards_found} achievement(s) on Exophase — all already synced, nothing new to add.`,
        );
      }
    } catch (e) {
      window.alert(e instanceof Error ? e.message : "Import failed.");
    } finally {
      setImportingCatalog(false);
    }
  }

  function goBack() {
    // Prefer real browser back (preserves scroll position / filters on the
    // page that linked here); fall back to the library if we were opened
    // directly (e.g. a bookmark or shared link — react-router gives the
    // initial entry a "default" key, meaning there's no in-app history).
    if (location.key !== "default") navigate(-1);
    else navigate("/");
  }

  const visibleAchs = useMemo(() => {
    if (!achs) return null;
    const q = search.trim().toLowerCase();
    let list = achs.filter((a) => {
      if (status === "unlocked" && !a.unlocked) return false;
      if (status === "locked" && a.unlocked) return false;
      if (q && !`${a.name ?? ""} ${a.description ?? ""}`.toLowerCase().includes(q)) return false;
      return true;
    });
    list = [...list];
    switch (sort) {
      case "name":
        list.sort((a, b) => (a.name ?? a.platform_ach_id).localeCompare(b.name ?? b.platform_ach_id));
        break;
      case "rarity":
        list.sort((a, b) => (a.rarity_pct ?? 101) - (b.rarity_pct ?? 101));
        break;
      case "points":
        list.sort((a, b) => (b.points ?? 0) - (a.points ?? 0));
        break;
      case "unlocked_at":
        list.sort((a, b) => (b.unlocked_at ?? "").localeCompare(a.unlocked_at ?? ""));
        break;
    }
    return list;
  }, [achs, search, status, sort]);

  // A failed background refetch keeps the loaded game on screen; the full
  // error state is only for a first load that never produced data.
  if (detailQuery.isError && !game) {
    return (
      <div className="py-16 text-center">
        <div role="alert" className="text-muted">{detailError}</div>
        <button
          onClick={goBack}
          className="mt-3 inline-flex items-center gap-1.5 text-sm text-accent hover:underline"
        >
          <ArrowLeft size={14} /> Back
        </button>
      </div>
    );
  }

  const art = game ? imgUrl(bannerArt(game)) : null;
  const pct = Math.round(game?.completion_pct ?? 0);
  const storeMeta = game ? PLATFORM_META[game.platform] : null;
  const storeUrl = game && storeMeta?.storeUrl ? storeMeta.storeUrl(game) : null;
  const storeUrlIsSearch = storeMeta?.storeUrlIsSearch ?? false;

  const hltbParts = game
    ? [
        ["Main", fmtHours(game.hltb_main)],
        ["Main + Extra", fmtHours(game.hltb_extra)],
        ["Completionist", fmtHours(game.hltb_complete)],
      ].filter(([, v]) => v)
    : [];

  return (
    <div>
      <button
        onClick={goBack}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted transition hover:text-slate-200"
      >
        <ArrowLeft size={15} /> Back
      </button>
      {detailQuery.isError && <CachedDataWarning className="mb-3" />}

      <Surface variant="glass" className="overflow-hidden shadow-2xl">
        {/* header banner */}
        <div className="relative">
          <div className="relative flex flex-col gap-4 p-4 sm:flex-row sm:p-5">
            {art && (
              <motion.img
                src={art}
                alt=""
                onError={imgUrlFallback}
                layoutId={`game-art-${game?.platform_game_id}`}
                className="h-32 w-full flex-shrink-0 rounded-md object-cover ring-1 ring-black/40 sm:h-24 sm:w-40"
              />
            )}
            <div className="min-w-0 flex-1">
              <h2 className="text-lg font-bold text-slate-100 sm:text-xl">{game?.name ?? "…"}</h2>
              {/* earned/total, playtime, last-played and points all live in the
                  stat hero below now — the old meta row duplicated them */}
              <div className="mt-3 flex items-center gap-2">
                {game && <PlatformBadge platform={game.platform} console={game.psn_console} />}
                {storeUrl && (
                  <a
                    href={storeUrl}
                    target="_blank"
                    rel="noopener"
                    title={storeUrlIsSearch ? "Search the store for this game — not a guaranteed exact match" : undefined}
                    className={BUTTON_SKINS.ghost}
                  >
                    {storeUrlIsSearch ? "Search Store" : "Store"} <ExternalLink size={11} />
                  </a>
                )}
                {game && (
                  <a
                    href={game.guide_url || gameDirectUrl(game.platform, game.name) || guideSearchUrl(game.platform, game.name)}
                    target="_blank"
                    rel="noopener"
                    title="Find guides for this game"
                    className={BUTTON_SKINS.ghost}
                  >
                    Guides <ExternalLink size={11} />
                  </a>
                )}
                {game && (
                  <Button variant="ghost" onClick={() => setChangingCover(true)} className="ml-auto">
                    <ImageUp size={12} /> Change Art
                  </Button>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* stat hero — the numbers this page exists to answer, at a size that
            can be read straight off the header instead of being hunted for in
            a meta row or the sidebar */}
        {/* auto-fit: tiles share the row equally for any count (4 tiles -> 4
            across, no orphan), and the 200px floor wraps the row before the
            value text can truncate — the ring + icon chip eat ~110px of a tile */}
        <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-2 border-b border-line/50 px-4 pb-4">
          {game && fmtPlaytime(game.playtime_minutes) && (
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
            value={game ? `${game.earned_achievements}/${game.total_achievements}` : "—"}
            ringPct={pct}
            ringSize={44}
          />
          {hltbParts.length > 0 && (
            <StatTile
              label="Time to beat"
              tone="warn"
              icon={<Timer size={18} />}
              value={hltbParts[0][1]!}
            />
          )}
          {game && game.total_points > 0 && (
            <StatTile
              label="Points"
              tone="accent"
              icon={<Coins size={18} />}
              value={fmtNum(game.total_points)}
            />
          )}
          {game && fmtDate(game.last_played_at) && (
            <StatTile
              label="Last played"
              tone="accent"
              icon={<Calendar size={18} />}
              value={fmtDate(game.last_played_at)!}
            />
          )}
        </div>

        {/* no separate progress bar here: the completion tile's ring already
            shows the same percentage, so a second bar underneath said it twice */}

        {/* main content: achievements + sidebar */}
        <div className="grid grid-cols-1 gap-4 p-3 lg:grid-cols-[1fr_260px]">
          <div className="min-w-0">
            {/* toolbar */}
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <div className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 backdrop-blur-sm">
                <Search size={14} className="flex-shrink-0 text-faint" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search achievements…"
                  className="w-full min-w-0 bg-transparent text-sm text-slate-100 outline-none placeholder:text-faint"
                />
              </div>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value as StatusFilter)}
                className="rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-slate-200 outline-none backdrop-blur-sm"
              >
                <option value="all">All achievements</option>
                <option value="unlocked">Unlocked</option>
                <option value="locked">Locked</option>
              </select>
              <select
                value={sort}
                onChange={(e) => setSort(e.target.value as SortKey)}
                className="rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-slate-200 outline-none backdrop-blur-sm"
              >
                {SORTS.map((s) => (
                  <option key={s.key} value={s.key}>{s.label}</option>
                ))}
              </select>
              {game && (game.platform === "steam" || game.platform === "xbox") && (
                <button
                  onClick={refreshGuideLinks}
                  disabled={refreshGuides.isPending}
                  title="Re-check achievement guide links"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-muted backdrop-blur-sm transition hover:text-slate-200 disabled:opacity-50"
                >
                  <RefreshCw size={14} className={refreshGuides.isPending ? "animate-spin" : ""} />
                  Refresh guide links
                </button>
              )}
              {user.is_admin && game && game.platform === "xbox" && (
                <button
                  onClick={importExophaseCatalog}
                  disabled={importingCatalog}
                  title="Fetch the full locked+unlocked catalog (with icons) from Exophase — for legacy Xbox 360 titles, Xbox's own API only ever confirms earned achievements"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-2 text-sm text-muted backdrop-blur-sm transition hover:text-slate-200 disabled:opacity-50"
                >
                  <DownloadCloud size={14} className={importingCatalog ? "animate-pulse" : ""} />
                  Import full catalog
                </button>
              )}
            </div>

            {achsQuery.isError && !achsQuery.data ? (
              <div role="alert" className="py-10 text-center text-sm text-red-400">
                {achievementsError}
              </div>
            ) : (
              <>
                {achsQuery.isError && <CachedDataWarning className="py-2 text-center" />}
                {achsQuery.isPending ? (
                  <div className="py-10 text-center text-muted">Loading achievements…</div>
                ) : !achs || achs.length === 0 ? (
              <div className="py-10 text-center text-muted">No achievement details stored.</div>
            ) : visibleAchs && visibleAchs.length === 0 ? (
              <div className="py-10 text-center text-muted">No achievements match your filters.</div>
            ) : (
              <ul className="space-y-1">
                {visibleAchs!.map((a) => {
                  const unlocked = !!a.unlocked;
                  return (
                    <li
                      key={a.platform_ach_id}
                      className={`flex items-center gap-3 rounded-lg border p-2 transition hover:border-accent/30 hover:bg-ink-800/50 ${
                        unlocked ? "border-line/40 bg-ink-800/50" : "border-line/30 bg-ink-900/40"
                      }`}
                    >
                      <div className="relative h-11 w-11 flex-shrink-0 overflow-hidden rounded-md bg-ink-900">
                        {a.icon_url ? (
                          <img
                            src={imgUrl(a.icon_url)} onError={imgUrlFallback}
                            alt=""
                            className={`h-full w-full object-cover ${unlocked ? "" : "grayscale"}`}
                            loading="lazy"
                          />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-faint">
                            <Trophy size={16} />
                          </div>
                        )}
                        {!unlocked && (
                          <div className="absolute inset-0 flex items-center justify-center bg-black/40">
                            <Lock size={13} className="text-slate-300" />
                          </div>
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-medium text-slate-100">{a.name || a.platform_ach_id}</div>
                        {a.description && <div className="truncate text-xs text-muted">{a.description}</div>}
                      </div>
                      <div className="flex-shrink-0 text-right">
                        {a.rarity_pct != null && (
                          <div className={`text-xs font-semibold ${RARITY_TIER_CLASS[rarityTier(a.rarity_pct)]}`}>
                            {a.rarity_pct}%
                          </div>
                        )}
                        {unlocked && fmtDate(a.unlocked_at) && (
                          <div className="text-[11px] text-faint">{fmtDate(a.unlocked_at)}</div>
                        )}
                      </div>
                      {!unlocked && game && (
                        <GuideLink
                          platform={game.platform}
                          gameName={game.name}
                          achievementName={a.name}
                          achievementGuideUrl={a.guide_url}
                          gameGuideUrl={game.guide_url}
                        />
                      )}
                    </li>
                  );
                })}
              </ul>
                )}
              </>
            )}
          </div>

          {/* sidebar */}
          <div className="space-y-3 lg:border-l lg:border-line/50 lg:pl-4">
            {hltbParts.length > 1 && (
              <div className="rounded-lg border border-line/50 bg-ink-900/50 p-3 backdrop-blur-sm">
                <div className="mb-1.5 text-xs font-semibold text-slate-200">Time to beat</div>
                <div className="space-y-1 text-xs text-muted">
                  {hltbParts.map(([label, v]) => (
                    <div key={label} className="flex justify-between">
                      <span>{label}</span>
                      <span className="text-slate-300">{v}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {game && game.rarity_summary.length > 0 && (
              <div className="rounded-lg border border-line/50 bg-ink-900/50 p-3 backdrop-blur-sm">
                <div className="mb-1.5 text-xs font-semibold text-slate-200">Rarity breakdown</div>
                <RarityBar
                  segments={game.rarity_summary.map((r) => ({
                    label: r.tier,
                    count: r.cnt,
                    color: RARITY_TIER_HEX[r.tier],
                    textClass: RARITY_TIER_CLASS[r.tier],
                  }))}
                />
              </div>
            )}
          </div>
        </div>
      </Surface>

      {changingCover && game && (
        <ChangeCoverModal
          gameId={game.platform_game_id}
          initialQuery={game.name}
          onClose={() => setChangingCover(false)}
          onChanged={() => {
            void queryClient.invalidateQueries({ queryKey: ["game", gameId] });
          }}
        />
      )}
    </div>
  );
}
