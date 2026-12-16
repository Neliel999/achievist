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
});
