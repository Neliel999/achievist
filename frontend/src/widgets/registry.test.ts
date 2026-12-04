import { describe, expect, it } from "vitest";
import type { WidgetSettings } from "../types";
import {
  DEFAULT_HOME_LAYOUT,
  MAX_H,
  MAX_W,
  WIDGETS,
  WIDGET_IDS,
  moveWidget,
  normalizeHomeLayout,
  reorderWidgets,
  setWidgetPrefs,
  setWidgetVisibility,
  visibleWidgetIds,
  widgetSetting,
  widgetSpan,
} from "./registry";

/**
 * The layout arithmetic behind the dashboard, away from React. These are the
 * rules a saved layout is put through, and every one of them exists because
 * breaking it is a visible bug — a widget that vanishes, duplicates, or
 * reappears at the bottom after being hidden.
 */

describe("normalizeHomeLayout", () => {
  it("gives an untouched install the dashboard Home had before widgets", () => {
    expect(normalizeHomeLayout(null)).toEqual({
      order: ["milestones", "quick-wins", "chase-list"],
      hidden: [],
    });
    expect(normalizeHomeLayout(undefined)).toEqual(DEFAULT_HOME_LAYOUT);
    expect(normalizeHomeLayout({ order: [], hidden: [] })).toEqual(DEFAULT_HOME_LAYOUT);
  });

  it("keeps a saved order as served", () => {
    // quick-wins is appended on the end: it's on by default and this saved
    // layout predates it, so it joins the dashboard rather than disappearing.
    expect(normalizeHomeLayout({ order: ["chase-list", "milestones"], hidden: ["chase-list"] })).toEqual({
      order: ["chase-list", "milestones", "quick-wins"],
      hidden: ["chase-list"],
    });
  });

  it("drops ids the app no longer ships", () => {
    // The server rejects unknown ids on save, but a stored layout outlives the
    // code that wrote it: the widget can be renamed or retired later.
    expect(
      normalizeHomeLayout({ order: ["milestones", "trophy-cabinet"], hidden: ["trophy-cabinet"] }),
    ).toEqual({ order: ["milestones", "quick-wins", "chase-list"], hidden: [] });
  });

  it("collapses duplicates", () => {
    expect(normalizeHomeLayout({ order: ["milestones", "milestones"], hidden: [] })).toEqual({
      order: ["milestones", "quick-wins", "chase-list"],
      hidden: [],
    });
  });

  it("appends a default-visible widget shipped after the layout was saved", () => {
    // A layout saved before last-played existed is loaded by a build that has
    // it: on-by-default panels join, opt-in ones wait in the picker.
    const layout = normalizeHomeLayout({ order: ["milestones"], hidden: [] });
    expect(layout.order.slice(0, 1)).toEqual(["milestones"]);
    expect(layout.order).toEqual(
      expect.arrayContaining(WIDGETS.filter((w) => w.defaultVisible).map((w) => w.id)),
    );
    expect(layout.order).not.toContain("last-played");
  });

  it("never resurrects a widget the user hid", () => {
    const layout = normalizeHomeLayout({ order: ["milestones", "quick-wins"], hidden: ["quick-wins"] });
    expect(layout.hidden).toEqual(["quick-wins"]);
  });

  it("narrows hidden to widgets that actually have a slot", () => {
    // A hidden id with no order position could never be shown again.
    expect(normalizeHomeLayout({ order: ["milestones"], hidden: ["last-played"] }).hidden).toEqual(
      [],
    );
  });
});

describe("visibleWidgetIds", () => {
  it("drops hidden widgets and keeps the rest in order", () => {
    expect(
      visibleWidgetIds({ order: ["chase-list", "milestones", "quick-wins"], hidden: ["milestones"] }),
    ).toEqual(["chase-list", "quick-wins"]);
  });
});

describe("setWidgetVisibility", () => {
  it("puts a re-shown widget back in its old slot", () => {
    const hidden = setWidgetVisibility(
      { order: ["milestones", "quick-wins", "chase-list"], hidden: [] },
      "quick-wins",
      false,
    );
    expect(hidden).toEqual({
      order: ["milestones", "quick-wins", "chase-list"],
      hidden: ["quick-wins"],
    });
    expect(setWidgetVisibility(hidden, "quick-wins", true)).toEqual({
      order: ["milestones", "quick-wins", "chase-list"],
      hidden: [],
    });
  });

  it("appends a widget that was never on the dashboard", () => {
    expect(setWidgetVisibility({ order: ["milestones"], hidden: [] }, "last-played", true)).toEqual({
      order: ["milestones", "last-played"],
      hidden: [],
    });
  });
});

describe("moveWidget", () => {
  it("swaps with the neighbour in the visible sequence", () => {
    expect(
      moveWidget({ order: ["milestones", "quick-wins", "chase-list"], hidden: [] }, "chase-list", -1),
    ).toEqual({ order: ["milestones", "chase-list", "quick-wins"], hidden: [] });
  });

  it("steps over a hidden widget instead of moving into it", () => {
    // With quick-wins hidden, pressing "up" on chase-list has to land it above
    // milestones — a raw array swap would trade places with the invisible
    // widget and appear to do nothing.
    const moved = moveWidget(
      { order: ["milestones", "quick-wins", "chase-list"], hidden: ["quick-wins"] },
      "chase-list",
      -1,
    );
    expect(visibleWidgetIds(moved)).toEqual(["chase-list", "milestones"]);
    // and the hidden widget keeps the slot it had
    expect(moved.order[1]).toBe("quick-wins");
  });

  it("does nothing at the ends", () => {
    const layout = { order: ["milestones", "quick-wins"], hidden: [] };
    expect(moveWidget(layout, "milestones", -1)).toBe(layout);
    expect(moveWidget(layout, "quick-wins", 1)).toBe(layout);
  });
});

describe("reorderWidgets", () => {
  it("drops a widget into the target's place", () => {
    const moved = reorderWidgets(
      { order: ["milestones", "quick-wins", "chase-list"], hidden: [] },
      "chase-list",
      "milestones",
    );
    expect(visibleWidgetIds(moved)).toEqual(["chase-list", "milestones", "quick-wins"]);
  });

  it("ignores a drop onto itself or onto an unknown id", () => {
    const layout = { order: ["milestones", "quick-wins"], hidden: [] };
    expect(reorderWidgets(layout, "milestones", "milestones")).toBe(layout);
    expect(
      reorderWidgets(layout, "milestones", "last-played" as never),
    ).toBe(layout);
  });
});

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

  it("gives every widget a title, a description and an empty hint", () => {
    for (const w of WIDGETS) {
      expect(w.title.length).toBeGreaterThan(0);
      expect(w.description.length).toBeGreaterThan(0);
      expect(w.emptyHint.length).toBeGreaterThan(0);
    }
  });
});

describe("widget prefs (sizes + settings)", () => {
  it("clamps spans to the grid and keeps only settings the widget declares", () => {
    const layout = normalizeHomeLayout({
      order: ["last-played"],
      hidden: [],
      widgets: {
        // a hand-edited or newer-server row: clamp, don't crash
        "last-played": { w: 99, h: -2, settings: { count: 500, bogus: 1 } as unknown as WidgetSettings },
        "platform-breakdown": { settings: { chart: "pie" } },
        "retired-widget": { w: 2 },
      },
    });
    expect(layout.widgets).toEqual({
      "last-played": { w: MAX_W, h: 1, settings: { count: 20 } },
      "platform-breakdown": { settings: { chart: "pie" } },
    });
  });

  it("leaves the widgets key absent when nothing valid remains", () => {
    const layout = normalizeHomeLayout({
      order: ["milestones"],
      hidden: [],
      widgets: { "retired-widget": { w: 2 } },
    });
    expect(layout.widgets).toBeUndefined();
  });

  it("widgetSpan defaults to a full-width card", () => {
    expect(widgetSpan({ order: [], hidden: [] }, "milestones")).toEqual({ w: MAX_W, h: 3 });
    expect(widgetSpan({ order: [], hidden: [], widgets: { milestones: { w: 2, h: 5 } } }, "milestones")).toEqual({
      w: 2,
      h: 5,
    });
  });

  it("widgetSetting falls back to the widget's declared default", () => {
    const empty = { order: [], hidden: [] };
    expect(widgetSetting(empty, "recent-unlocks", "days")).toBe(7);
    expect(widgetSetting(empty, "last-played", "count")).toBe(5);
    expect(widgetSetting(empty, "platform-breakdown", "chart")).toBe("list");
    expect(
      widgetSetting(
        { order: [], hidden: [], widgets: { "recent-unlocks": { settings: { days: 30 } } } },
        "recent-unlocks",
        "days",
      ),
    ).toBe(30);
  });

  it("setWidgetPrefs deep-merges settings and keeps the other spans", () => {
    const base = {
      order: ["last-played"],
      hidden: [],
      widgets: { "last-played": { w: 2, settings: { count: 5 } } },
    };
    const next = setWidgetPrefs(base, "last-played", { settings: { count: 9 } });
    expect(next.widgets?.["last-played"]).toEqual({ w: 2, settings: { count: 9 } });
    // and a resize patch leaves settings alone
    const resized = setWidgetPrefs(base, "last-played", { w: 4 });
    expect(resized.widgets?.["last-played"]).toEqual({ w: 4, settings: { count: 5 } });
  });

  it("every declared setting key is one the server validates", () => {
    // the two halves of the contract drift apart easily; the specs here and
    // WIDGET_INT_SETTINGS / WIDGET_ENUM_SETTINGS in app/main.py must agree
    for (const w of WIDGETS) {
      for (const s of w.settings ?? []) {
        expect(["count", "days", "chart"]).toContain(s.key);
      }
    }
    expect(MAX_H).toBeGreaterThan(0);
  });
});
