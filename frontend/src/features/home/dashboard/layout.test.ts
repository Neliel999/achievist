import { describe, expect, it } from "vitest";
import type { HomeLayout, WidgetSettings } from "../../../types";
import { DEFAULT_HOME_LAYOUT, WIDGETS, WIDGET_IDS } from "../widgets/registry";
import {
  applyGridItems,
  DEFAULT_H,
  DEFAULT_W,
  GRID_COLS,
  gridItemsFor,
  LAYOUT_SCHEMA_VERSION,
  MAX_H,
  MAX_W,
  MAX_Y,
  moveWidget,
  normalizeLayout,
  reorderWidgets,
  sameLayout,
  setWidgetPrefs,
  setWidgetVisibility,
  visibleWidgetIds,
  widgetSpan,
} from "./layout";

/** The layout arithmetic behind the dashboard, away from React. These are the
 * rules a saved layout is put through, and every one of them exists because
 * breaking it is a visible bug — a widget that vanishes, duplicates, or
 * reappears at the bottom after being hidden. */

const normalize = (raw: HomeLayout | null | undefined) => normalizeLayout(raw, WIDGETS, DEFAULT_HOME_LAYOUT);

describe("normalizeLayout", () => {
  it("gives an untouched install the dashboard the page shipped with, stamped at the schema version", () => {
    expect(normalize(null)).toEqual({ ...DEFAULT_HOME_LAYOUT, version: LAYOUT_SCHEMA_VERSION });
    expect(normalize(undefined)).toEqual({ ...DEFAULT_HOME_LAYOUT, version: LAYOUT_SCHEMA_VERSION });
    expect(normalize({ order: [], hidden: [] })).toEqual({ ...DEFAULT_HOME_LAYOUT, version: LAYOUT_SCHEMA_VERSION });
  });

  it("keeps a saved order as served", () => {
    // quick-wins is appended on the end: it's on by default and this saved
    // layout predates it, so it joins the dashboard rather than disappearing.
    expect(normalize({ order: ["chase-list", "milestones"], hidden: ["chase-list"] })).toEqual({
      order: ["chase-list", "milestones", "quick-wins"],
      hidden: ["chase-list"],
      version: LAYOUT_SCHEMA_VERSION,
    });
  });

  it("drops ids the app no longer ships", () => {
    // The server rejects unknown ids on save, but a stored layout outlives the
    // code that wrote it: the widget can be renamed or retired later.
    expect(normalize({ order: ["milestones", "trophy-cabinet"], hidden: ["trophy-cabinet"] })).toEqual({
      ...DEFAULT_HOME_LAYOUT,
      version: LAYOUT_SCHEMA_VERSION,
    });
  });

  it("collapses duplicates", () => {
    expect(normalize({ order: ["milestones", "milestones"], hidden: [] })).toEqual({
      ...DEFAULT_HOME_LAYOUT,
      version: LAYOUT_SCHEMA_VERSION,
    });
  });

  it("appends a default-visible widget shipped after the layout was saved", () => {
    // A layout saved before last-played existed is loaded by a build that has
    // it: on-by-default panels join, opt-in ones wait in the picker.
    const layout = normalize({ order: ["milestones"], hidden: [] });
    expect(layout.order.slice(0, 1)).toEqual(["milestones"]);
    expect(layout.order).toEqual(
      expect.arrayContaining(WIDGETS.filter((w) => w.defaultVisible).map((w) => w.id)),
    );
    expect(layout.order).not.toContain("last-played");
  });

  it("never resurrects a widget the user hid", () => {
    const layout = normalize({ order: ["milestones", "quick-wins"], hidden: ["quick-wins"] });
    expect(layout.hidden).toEqual(["quick-wins"]);
  });

  it("narrows hidden to widgets that actually have a slot", () => {
    // A hidden id with no order position could never be shown again.
    expect(normalize({ order: ["milestones"], hidden: ["last-played"] }).hidden).toEqual([]);
  });
});

describe("visibleWidgetIds", () => {
  it("drops hidden widgets and keeps the rest in order", () => {
    expect(
      visibleWidgetIds({ order: ["chase-list", "milestones", "quick-wins"], hidden: ["milestones"] }, WIDGET_IDS),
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

describe("grid positions (schema v2)", () => {
  it("shelf-packs widgets without a stored position in render order", () => {
    // default spans are full-width 6x3, so each widget gets its own row
    const items = gridItemsFor({ order: ["milestones", "quick-wins"], hidden: [] }, ["milestones", "quick-wins"]);
    expect(items).toEqual([
      { id: "milestones", x: 0, y: 0, w: DEFAULT_W, h: DEFAULT_H },
      { id: "quick-wins", x: 0, y: 3, w: DEFAULT_W, h: DEFAULT_H },
    ]);
  });

  it("packs narrow widgets side by side and wraps full-width ones", () => {
    const layout: HomeLayout = {
      order: ["last-played", "recent-unlocks", "milestones"],
      hidden: [],
      widgets: {
        "last-played": { w: 3, h: 2 },
        "recent-unlocks": { w: 3, h: 4 },
        milestones: { w: 6, h: 3 },
      },
    };
    expect(gridItemsFor(layout, ["last-played", "recent-unlocks", "milestones"])).toEqual([
      { id: "last-played", x: 0, y: 0, w: 3, h: 2 },
      { id: "recent-unlocks", x: 3, y: 0, w: 3, h: 4 },
      { id: "milestones", x: 0, y: 4, w: 6, h: 3 },
    ]);
  });

  it("keeps stored x/y positions and only packs the ones missing", () => {
    const layout: HomeLayout = {
      order: ["milestones", "quick-wins"],
      hidden: [],
      widgets: { "quick-wins": { x: 4, y: 2, w: 2, h: 2 } },
    };
    expect(gridItemsFor(layout, ["milestones", "quick-wins"])).toEqual([
      { id: "milestones", x: 0, y: 0, w: DEFAULT_W, h: DEFAULT_H },
      { id: "quick-wins", x: 4, y: 2, w: 2, h: 2 },
    ]);
  });

  it("applyGridItems writes positions into prefs and re-derives order from the grid", () => {
    const layout: HomeLayout = { order: ["milestones", "quick-wins", "chase-list"], hidden: ["chase-list"] };
    const next = applyGridItems(layout, [
      { id: "quick-wins", x: 0, y: 0, w: 3, h: 2 },
      { id: "milestones", x: 3, y: 0, w: 3, h: 2 },
    ]);
    expect(next.order).toEqual(["quick-wins", "milestones", "chase-list"]);
    expect(next.widgets).toEqual({
      "quick-wins": { x: 0, y: 0, w: 3, h: 2 },
      milestones: { x: 3, y: 0, w: 3, h: 2 },
    });
    // hidden widgets keep their slot at the tail and their own prefs
    expect(next.hidden).toEqual(["chase-list"]);
  });

  it("sameLayout ignores key order and a missing version stamp", () => {
    const a = normalize({
      order: ["milestones", "quick-wins", "chase-list"],
      hidden: [],
      widgets: { milestones: { w: 2, h: 2 } },
    });
    const b: HomeLayout = {
      version: LAYOUT_SCHEMA_VERSION,
      hidden: [],
      order: ["milestones", "quick-wins", "chase-list"],
      widgets: { milestones: { h: 2, w: 2 } },
    };
    expect(sameLayout(a, b)).toBe(true);
    expect(sameLayout(a, { ...a, order: ["quick-wins", "milestones", "chase-list"] })).toBe(false);
  });
});

describe("moveWidget / reorderWidgets (grid-cell swaps)", () => {
  it("swaps grid cells with the visual neighbour", () => {
    const moved = moveWidget(
      { order: ["milestones", "quick-wins", "chase-list"], hidden: [] },
      "chase-list",
      -1,
      WIDGET_IDS,
    );
    expect(visibleWidgetIds(moved, WIDGET_IDS)).toEqual(["milestones", "chase-list", "quick-wins"]);
    expect(moved.widgets?.["chase-list"]).toMatchObject({ x: 0, y: 3 });
    expect(moved.widgets?.["quick-wins"]).toMatchObject({ x: 0, y: 6 });
  });

  it("steps over a hidden widget instead of moving into it", () => {
    // With quick-wins hidden, pressing "up" on chase-list has to land it above
    // milestones — a raw array swap would trade places with the invisible
    // widget and appear to do nothing.
    const moved = moveWidget(
      { order: ["milestones", "quick-wins", "chase-list"], hidden: ["quick-wins"] },
      "chase-list",
      -1,
      WIDGET_IDS,
    );
    expect(visibleWidgetIds(moved, WIDGET_IDS)).toEqual(["chase-list", "milestones"]);
    // and the hidden widget keeps its slot at the tail
    expect(moved.order[2]).toBe("quick-wins");
  });

  it("does nothing at the ends", () => {
    const layout = { order: ["milestones", "quick-wins"], hidden: [] };
    expect(moveWidget(layout, "milestones", -1, WIDGET_IDS)).toBe(layout);
    expect(moveWidget(layout, "quick-wins", 1, WIDGET_IDS)).toBe(layout);
  });

  it("reorderWidgets drops a widget into the target's cell (cell swap)", () => {
    const moved = reorderWidgets(
      { order: ["milestones", "quick-wins", "chase-list"], hidden: [] },
      "chase-list",
      "milestones",
      WIDGET_IDS,
    );
    // chase-list takes milestones' cell (top row); milestones falls to
    // chase-list's old cell at the bottom
    expect(visibleWidgetIds(moved, WIDGET_IDS)).toEqual(["chase-list", "quick-wins", "milestones"]);
    expect(moved.widgets?.["chase-list"]).toMatchObject({ x: 0, y: 0 });
    expect(moved.widgets?.["milestones"]).toMatchObject({ x: 0, y: 6 });
  });

  it("ignores a drop onto itself or onto an unknown id", () => {
    const layout = { order: ["milestones", "quick-wins"], hidden: [] };
    expect(reorderWidgets(layout, "milestones", "milestones", WIDGET_IDS)).toBe(layout);
    expect(reorderWidgets(layout, "milestones", "last-played" as never, WIDGET_IDS)).toBe(layout);
  });
});

describe("widget prefs (position + sizes + settings)", () => {
  it("clamps spans and positions to the grid and keeps only settings the widget declares", () => {
    const layout = normalize({
      order: ["last-played"],
      hidden: [],
      widgets: {
        // a hand-edited or newer-server row: clamp, don't crash
        "last-played": { x: 99, y: -5, w: 99, h: -2, settings: { count: 500, bogus: 1 } as unknown as WidgetSettings },
        "platform-breakdown": { settings: { chart: "pie" } },
        "retired-widget": { w: 2 },
      },
    });
    expect(layout.widgets).toEqual({
      "last-played": { x: GRID_COLS - 1, y: 0, w: MAX_W, h: 1, settings: { count: 20 } },
      "platform-breakdown": { settings: { chart: "pie" } },
    });
  });

  it("leaves the widgets key absent when nothing valid remains", () => {
    const layout = normalize({
      order: ["milestones"],
      hidden: [],
      widgets: { "retired-widget": { w: 2 } },
    });
    expect(layout.widgets).toBeUndefined();
  });

  it("widgetSpan defaults to a full-width card", () => {
    expect(widgetSpan({ order: [], hidden: [] }, "milestones")).toEqual({ w: MAX_W, h: DEFAULT_H });
    expect(widgetSpan({ order: [], hidden: [], widgets: { milestones: { w: 2, h: 5 } } }, "milestones")).toEqual({
      w: 2,
      h: 5,
    });
    expect(MAX_Y).toBeGreaterThan(MAX_H);
  });

  it("setWidgetPrefs deep-merges settings and keeps the other fields", () => {
    const base = {
      order: ["last-played"],
      hidden: [],
      widgets: { "last-played": { x: 0, y: 0, w: 2, settings: { count: 5 } } },
    };
    const next = setWidgetPrefs(base, "last-played", { settings: { count: 9 } });
    expect(next.widgets?.["last-played"]).toEqual({ x: 0, y: 0, w: 2, settings: { count: 9 } });
    // and a resize patch leaves settings alone
    const resized = setWidgetPrefs(base, "last-played", { w: 4 });
    expect(resized.widgets?.["last-played"]).toEqual({ x: 0, y: 0, w: 4, settings: { count: 5 } });
  });
});
