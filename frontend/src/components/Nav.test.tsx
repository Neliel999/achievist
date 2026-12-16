import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Nav, visibleTabs } from "./Nav";

function renderNav(props: Parameters<typeof Nav>[0]) {
  return render(
    <MemoryRouter>
      <Nav {...props} />
    </MemoryRouter>,
  );
}

/**
 * Maintenance acts on the whole install — the cover job overwrites everyone's
 * manually chosen art — so it must not be reachable from a non-admin account.
 */
describe("Nav", () => {
  it("hides the Maintenance tab from non-admins", () => {
    renderNav({ tab: "home", isAdmin: false });
    expect(screen.queryByRole("link", { name: /maintenance/i })).toBeNull();
    expect(screen.getByRole("link", { name: /home/i })).toBeTruthy();
  });

  it("shows it to admins", () => {
    renderNav({ tab: "home", isAdmin: true });
    expect(screen.getByRole("link", { name: /maintenance/i })).toBeTruthy();
  });

  it("defaults to hiding it when isAdmin is not passed", () => {
    renderNav({ tab: "home" });
    expect(screen.queryByRole("link", { name: /maintenance/i })).toBeNull();
  });

  it("reports the same set through visibleTabs, which App uses to vet ?tab=", () => {
    expect(visibleTabs(false)).not.toContain("maintenance");
    expect(visibleTabs(true)).toContain("maintenance");
    // everything else is for everyone
    expect(visibleTabs(false)).toEqual(
      expect.arrayContaining(["home", "games", "achievements", "activity", "accounts", "statistics", "leaderboard"]),
    );
  });

  /**
   * The mobile layout is the same <nav> restyled below sm, not a second bar:
   * two of them would double every 'nav a' selector, aria-current and skip-link
   * stop. jsdom has no layout engine, so these read the classes that carry the
   * breakpoint gate — the real check is the 390px sweep in e2e/test_layout.py.
   */
  it("renders exactly one nav, whose bottom-bar styling is max-sm only", () => {
    renderNav({ tab: "home", isAdmin: true });

    const navs = screen.getAllByRole("navigation");
    expect(navs).toHaveLength(1);
    const nav = navs[0];

    // fixed to the viewport bottom, above the modals' z-60/z-70, with its own
    // safe-area padding because body padding does not move fixed elements
    expect(nav.className).toContain("max-sm:fixed");
    expect(nav.className).toContain("max-sm:bottom-0");
    expect(nav.className).toContain("max-sm:z-40");
    expect(nav.className).toContain("max-sm:pb-[env(safe-area-inset-bottom)]");
    // nothing gated the other way round: at sm and up the nav is the plain row
    // that sits above the content, so no unprefixed `fixed`/`bottom-` leaks in
    const unprefixed = nav.className
      .split(/\s+/)
      .filter((cls) => !cls.startsWith("max-sm:") && /^(fixed|sticky|bottom-|inset-|z-)/.test(cls));
    expect(unprefixed).toEqual([]);
  });

  it("keeps the sideways-scroll fallback for the ninth (admin) tab", () => {
    renderNav({ tab: "home", isAdmin: true });
    const scrollRow = screen.getByRole("navigation").querySelector("[class*='overflow-x-auto']");
    expect(scrollRow).toBeTruthy();
    // nine labels with icons at 390px cannot fit; the icons are what keeps the
    // items narrow enough that the bar scrolls instead of the page
    expect(screen.getAllByRole("link")).toHaveLength(9);
  });

  it("marks only the active tab with aria-current", () => {
    renderNav({ tab: "activity" });
    const current = screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
    expect(current).toHaveLength(1);
    expect(current[0].textContent).toContain("Activity");
  });
});
