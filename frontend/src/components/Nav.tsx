import { Link } from "react-router-dom";
import { Gamepad2, Settings2, BarChart3, Activity, Wrench, Trophy, Crown, House, SlidersHorizontal } from "lucide-react";

/** Route for a tab key — tabs are real routes now, so nav items are links. */
export function tabPath(key: Tab): string {
  return key === "home" ? "/" : `/${key}`;
}

export type Tab =
  | "home"
  | "games"
  | "achievements"
  | "activity"
  | "accounts"
  | "statistics"
  | "leaderboard"
  | "preferences"
  | "maintenance";

const TABS: { key: Tab; label: string; icon: React.ReactNode; adminOnly?: boolean }[] = [
  { key: "home", label: "Home", icon: <House size={16} /> },
  { key: "games", label: "Games", icon: <Gamepad2 size={16} /> },
  { key: "achievements", label: "Achievements", icon: <Trophy size={16} /> },
  { key: "activity", label: "Activity", icon: <Activity size={16} /> },
  { key: "accounts", label: "Accounts", icon: <Settings2 size={16} /> },
  { key: "statistics", label: "Statistics", icon: <BarChart3 size={16} /> },
  { key: "leaderboard", label: "Leaderboard", icon: <Crown size={16} /> },
  { key: "preferences", label: "Preferences", icon: <SlidersHorizontal size={16} /> },
  { key: "maintenance", label: "Maintenance", icon: <Wrench size={16} />, adminOnly: true },
];

export function visibleTabs(isAdmin: boolean): Tab[] {
  return TABS.filter((t) => !t.adminOnly || isAdmin).map((t) => t.key);
}

export function Nav({
  tab,
  accountErrors = 0,
  isAdmin = false,
}: {
  tab: Tab;
  accountErrors?: number;
  isAdmin?: boolean;
}) {
  const tabs = TABS.filter((t) => !t.adminOnly || isAdmin);
  return (
    /*
     * One <nav>, two layouts — never a mobile bar plus a desktop row. Two of
     * them would double every `nav a` selector, aria-current and skip-link
     * stop, and the hidden copy would still be in the accessibility tree.
     *
     * Below sm it is the fixed bottom tab bar: fixed (not sticky) because it
     * lives inside a max-w container that scrolls away with the page, and its
     * own safe-area padding because the body's safe-area padding does not move
     * position:fixed elements. Left/right insets are the landscape notch: the
     * first and last tab would otherwise sit under it. z-40 keeps it under the
     * profile modal (z-60) and the command palette (z-70). Everything here is
     * max-sm: so the sm+ row above the content is untouched.
     */
    <nav className="max-sm:fixed max-sm:inset-x-0 max-sm:bottom-0 max-sm:z-40 max-sm:border-t max-sm:border-line max-sm:bg-ink-950/95 max-sm:pb-[env(safe-area-inset-bottom)] max-sm:pl-[env(safe-area-inset-left)] max-sm:pr-[env(safe-area-inset-right)] max-sm:backdrop-blur-md">
      {/* Scrolls sideways on mobile; wraps onto a second row on desktop.
          It used to be overflow-visible and nowrap above the sm breakpoint,
          which assumed the tabs always fit — once there were eight of them
          they did not, and the whole page scrolled sideways at 1024px. */}
      <div className="flex flex-nowrap gap-1 overflow-x-auto px-3 max-sm:gap-0.5 sm:flex-wrap sm:overflow-visible sm:px-0">
        {tabs.map((t) => (
          <Link
            key={t.key}
            to={tabPath(t.key)}
            aria-current={tab === t.key ? "page" : undefined}
            className={`relative inline-flex flex-shrink-0 flex-col items-center gap-0.5 whitespace-nowrap rounded-lg border px-2 py-1.5 text-[10px] font-medium backdrop-blur-sm transition sm:flex-row sm:gap-2 sm:px-3.5 sm:py-2 sm:text-sm ${
              tab === t.key
                ? "border-accent/40 bg-gradient-to-r from-accent/25 via-accent/15 to-accent-violet/25 text-accent shadow-glow"
                : "border-line/40 bg-ink-900/40 text-muted hover:bg-ink-800/70 hover:text-slate-100"
            }`}
          >
            {t.icon}
            {t.label}
            {t.key === "accounts" && accountErrors > 0 && (
              <span
                className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-red-500 text-[10px] font-bold text-white"
                title={`${accountErrors} account${accountErrors > 1 ? "s" : ""} with sync errors`}
              >
                {accountErrors}
              </span>
            )}
          </Link>
        ))}
      </div>
      {/* Hint that the bar scrolls, on narrow screens only — the admin's ninth
          tab still overflows 390px. It sits outside the scrolling row, or it
          would scroll away with it. */}
      <div className="pointer-events-none absolute inset-y-0 right-0 w-8 bg-gradient-to-l from-ink-950 to-transparent sm:hidden" />
    </nav>
  );
}
