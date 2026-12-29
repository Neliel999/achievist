import { motion } from "motion/react";
import { ExternalLink, ImageUp } from "lucide-react";
import type { GameDetail } from "../../types";
import { PlatformBadge } from "../../components/PlatformBadge";
import { Button, BUTTON_SKINS } from "../../components/ui";
import { gameDirectUrl, guideSearchUrl } from "../../lib/guideLink";
import { imgUrlFallback } from "../../lib/imgUrl";

export function GameDetailHeader({
  game,
  art,
  storeUrl,
  storeUrlIsSearch,
  onChangeArt,
}: {
  game: GameDetail;
  art: string | null;
  storeUrl: string | null;
  storeUrlIsSearch: boolean;
  onChangeArt: () => void;
}) {
  return (
    <div className="relative">
      <div className="relative flex flex-col gap-4 p-4 sm:flex-row sm:p-5">
        {art && (
          <motion.img
            src={art}
            alt=""
            onError={imgUrlFallback}
            layoutId={`game-art-${game.platform_game_id}`}
            className="h-32 w-full flex-shrink-0 rounded-md object-cover ring-1 ring-black/40 sm:h-24 sm:w-40"
          />
        )}
        <div className="min-w-0 flex-1">
          <h2 className="text-lg font-bold text-slate-100 sm:text-xl">{game.name}</h2>
          {/* earned/total, playtime, last-played and points all live in the
              stat hero below now — the old meta row duplicated them */}
          <div className="mt-3 flex items-center gap-2">
            <PlatformBadge platform={game.platform} console={game.psn_console} />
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
            <a
              href={game.guide_url || gameDirectUrl(game.platform, game.name) || guideSearchUrl(game.platform, game.name)}
              target="_blank"
              rel="noopener"
              title="Find guides for this game"
              className={BUTTON_SKINS.ghost}
            >
              Guides <ExternalLink size={11} />
            </a>
            <Button variant="ghost" onClick={onChangeArt} className="ml-auto">
              <ImageUp size={12} /> Change Art
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
