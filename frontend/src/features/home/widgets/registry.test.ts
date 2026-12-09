import { describe, expect, it } from "vitest";
import type { HomeLayout } from "../../../types";
import { widgetSetting, DEFAULT_HOME_LAYOUT, WIDGETS, WIDGET_IDS } from "./registry";

/**
 * The Home widget catalog: what panels exist, what they're called, and the
 * settings contract with the server. The layout arithmetic itself is tested
 * in dashboard/layout.test.ts.
 */

describe("registry", () => {
  it("keeps the ids unique and the default layout inside the catalog", () => {
    expect(new Set(WIDGET_IDS).size).toBe(WIDGET_IDS.length);
    expect(DEFAULT_HOME_LAYOUT.order.every((id) => WIDGET_IDS.includes(id as never))).toBe(true);
    // the three panels Home shipped with, in the order it shipped them
    expect(DEFAULT_HOME_LAYOUT).toEqual({
      order: ["milestones", "quick-wins", "chase-list"],
      hidden: [],
    });
  });

  it("gives every widget a title, a description, an empty hint and a tone", () => {
    for (const w of WIDGETS) {
      expect(w.title.length).toBeGreaterThan(0);
      expect(w.description.length).toBeGreaterThan(0);
      expect(w.emptyHint.length).toBeGreaterThan(0);
      expect(w.tone).toBeTruthy();
    }
  });

  it("every declared setting key is one the server validates", () => {
    // the two halves of the contract drift apart easily; the specs here and
    // WIDGET_INT_SETTINGS / WIDGET_ENUM_SETTINGS in app/main.py must agree
    for (const w of WIDGETS) {
      for (const s of w.settings ?? []) {
        expect(["count", "autoplaySec", "days", "chart"]).toContain(s.key);
      }
    }
  });
});

describe("widgetSetting", () => {
  const empty: HomeLayout = { order: [], hidden: [] };

  it("falls back to the widget's declared default", () => {
    expect(widgetSetting(empty, "recent-unlocks", "days")).toBe(7);
    expect(widgetSetting(empty, "last-played", "count")).toBe(5);
    expect(widgetSetting(empty, "last-played", "autoplaySec")).toBe(5);
    expect(widgetSetting(empty, "platform-breakdown", "chart")).toBe("list");
  });

  it("prefers the saved value", () => {
    const layout: HomeLayout = {
      order: [],
      hidden: [],
      widgets: { "recent-unlocks": { settings: { days: 30 } }, "last-played": { settings: { autoplaySec: 0 } } },
    };
    expect(widgetSetting(layout, "recent-unlocks", "days")).toBe(30);
    expect(widgetSetting(layout, "last-played", "autoplaySec")).toBe(0);
  });
});
