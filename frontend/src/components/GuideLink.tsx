import type { AnchorHTMLAttributes } from "react";
import { BookOpen, Search } from "lucide-react";
import { gameDirectUrl, guideSearchUrl } from "../lib/guideLink";

/**
 * The labeled "Guide" chip shown on locked achievements. Owns the link
 * fallback chain that used to be inlined at each call site (game detail,
 * achievement search, game compare):
 *
 *   server-confirmed per-achievement permalink
 *     -> server-confirmed game page
 *     -> client-side TA/TSA slug guess (works from a real browser)
 *     -> Google search (last resort, e.g. PSN/RetroAchievements)
 *
 * The first three open the guide site directly and get the accent chip with
 * a BookOpen icon; the search fallback gets a muted chip with a Search icon
 * and a tooltip saying so, so users can tell what they're about to open.
 */
export function GuideLink({
  platform,
  gameName,
  achievementName,
  achievementGuideUrl = null,
  gameGuideUrl = null,
  className = "",
  ...rest
}: {
  platform: string;
  gameName: string;
  achievementName?: string | null;
  achievementGuideUrl?: string | null;
  gameGuideUrl?: string | null;
  className?: string;
} & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href" | "target" | "rel" | "title" | "children">) {
  const direct = achievementGuideUrl || gameGuideUrl || gameDirectUrl(platform, gameName);
  const href = direct || guideSearchUrl(platform, gameName, achievementName);
  const isSearch = !direct;
  const name = achievementName ?? "this achievement";
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={isSearch ? `Search for a guide for ${name}` : `Open the guide for ${name}`}
      title={
        isSearch
          ? "No direct guide page — opens a Google search for this achievement"
          : "Open the guide for this achievement"
      }
      className={`inline-flex flex-shrink-0 items-center gap-1 whitespace-nowrap rounded-md border px-2 py-1 text-[11px] font-semibold transition ${
        isSearch
          ? "border-line/60 bg-ink-800/60 text-muted hover:border-accent/30 hover:text-accent"
          : "border-accent/30 bg-accent/10 text-accent hover:bg-accent/20 hover:shadow-glow"
      } ${className}`}
      {...rest}
    >
      {isSearch ? <Search size={13} /> : <BookOpen size={13} />}
      Guide
    </a>
  );
}
