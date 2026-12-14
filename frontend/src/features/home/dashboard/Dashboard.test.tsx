import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { HomeLayout } from "../../../types";
import { Dashboard } from "./Dashboard";
import { LAYOUT_SCHEMA_VERSION } from "./layout";
import { useDashboardLayout } from "./useDashboardLayout";
import type { WidgetDefinition } from "./types";

// The layout hook shouts through a toast when a save fails; these tests render
// without the app's ToastProvider.
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn(), achievement: vi.fn() }));
vi.mock("../../../lib/toast", () => ({ useToast: () => toast }));

type Ctx = Record<string, never>;

const catalog: WidgetDefinition<string, Ctx>[] = (["alpha", "beta", "gamma"] as const).map((id) => ({
  id,
  title: id[0].toUpperCase() + id.slice(1),
  description: `${id} panel`,
  icon: <span data-icon={id} />,
  defaultVisible: true,
  emptyHint: `${id} is empty`,
  render: () => <div>{id} body</div>,
}));

const DEFAULT: HomeLayout = { order: ["alpha", "beta", "gamma"], hidden: [] };

// Module-level so their identity is stable across renders (the hook's effects
// depend on them; a default parameter would be re-created every render and
// loop the effect).
const defaultLoad = async (): Promise<HomeLayout | null> => null;
const defaultSave = vi.fn(async (l: HomeLayout) => l as never);

function Harness({
  load = defaultLoad,
  save = defaultSave,
}: {
  load?: () => Promise<HomeLayout | null>;
  save?: (l: HomeLayout) => Promise<HomeLayout | null>;
} = {}) {
  const dash = useDashboardLayout<string>({ widgets: catalog, defaultLayout: DEFAULT, load, save });
  return (
    <div>
      <button onClick={dash.startCustomizing}>Customize</button>
      <button onClick={dash.stopCustomizing}>Done</button>
      <Dashboard widgets={catalog} ctx={{}} dash={dash} width={1200} />
    </div>
  );
}

const cell = (title: string) => {
  const el = screen.getByRole("heading", { name: title }).closest(".dashboard-cell");
  if (!el) throw new Error(`no cell around "${title}"`);
  return el as HTMLElement;
};
const titles = () =>
  screen
    .getAllByRole("heading", { level: 2 })
    .map((h) => h.textContent ?? "")
    .filter((t) => t !== "Widgets");

beforeEach(() => {
  vi.clearAllMocks();
});

describe("Dashboard grid", () => {
  it("renders the catalog's cells on the engine grid, shelf-packed by default", async () => {
    render(<Harness />);
    await screen.findByRole("heading", { name: "Alpha" });
    expect(titles()).toEqual(["Alpha", "Beta", "Gamma"]);
    // default span is a full-width 6x3 card, so each takes its own row
    expect(cell("Alpha").dataset).toMatchObject({ widget: "alpha", x: "0", y: "0", w: "6", h: "3" });
    expect(cell("Beta").dataset).toMatchObject({ x: "0", y: "3" });
    expect(cell("Gamma").dataset).toMatchObject({ x: "0", y: "6" });
    // the engine owns placement: cells are its grid items
    expect(document.querySelectorAll(".react-grid-item").length).toBe(3);
  });

  it("does not save on mount when the stored layout is already v2 (the engine echoes it back)", async () => {
    const save = vi.fn(async (l: HomeLayout) => l as never);
    const v2: HomeLayout = {
      order: ["alpha", "beta", "gamma"],
      hidden: [],
      version: LAYOUT_SCHEMA_VERSION,
      widgets: {
        alpha: { x: 0, y: 0, w: 6, h: 3 },
        beta: { x: 0, y: 3, w: 6, h: 3 },
        gamma: { x: 0, y: 6, w: 6, h: 3 },
      },
    };
    render(<Harness load={async () => v2} save={save} />);
    await screen.findByRole("heading", { name: "Alpha" });
    await new Promise((r) => setTimeout(r, 600)); // past the save debounce
    expect(save).not.toHaveBeenCalled();
  });

  it("does not save on mount for a legacy/default layout either (the echo only materializes positions)", async () => {
    const save = vi.fn(async (l: HomeLayout) => l as never);
    render(<Harness save={save} />); // load resolves to null -> default layout
    await screen.findByRole("heading", { name: "Alpha" });
    await new Promise((r) => setTimeout(r, 600)); // past the save debounce
    expect(save).not.toHaveBeenCalled();
  });

  it("shows the picker and drag handles only in customize mode", async () => {
    render(<Harness />);
    await screen.findByRole("heading", { name: "Alpha" });
    expect(screen.queryByRole("group", { name: /customize dashboard/i })).not.toBeInTheDocument();
    expect(document.querySelector(".dashboard-drag-handle")).toBeNull();
    // no extra room below the grid outside customize mode
    expect(document.querySelector(".dashboard-customizing")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Customize" }));
    expect(screen.getByRole("group", { name: /customize dashboard/i })).toBeInTheDocument();
    expect(document.querySelectorAll(".dashboard-drag-handle").length).toBe(3);
    // customize mode adds drop room below the last row (theme.css pads the
    // wrapper), so the bottommost widget's resize handle is reachable
    expect(document.querySelector(".dashboard-customizing")).not.toBeNull();
  });

  it("moves a cell with the arrow buttons and saves positions at the schema version", async () => {
    const save = vi.fn(async (l: HomeLayout) => l as never);
    render(<Harness save={save} />);
    await screen.findByRole("heading", { name: "Alpha" });
    fireEvent.click(screen.getByRole("button", { name: "Customize" }));

    fireEvent.click(screen.getByRole("button", { name: "Move Beta up" }));
    expect(cell("Beta").dataset.y).toBe("0");
    expect(cell("Alpha").dataset.y).toBe("3");
    expect(titles()).toEqual(["Beta", "Alpha", "Gamma"]);

    await waitFor(() => expect(save).toHaveBeenCalled());
    const calls = save.mock.calls;
    const saved = calls[calls.length - 1][0];
    expect(saved.version).toBe(LAYOUT_SCHEMA_VERSION);
    expect(saved.order).toEqual(["beta", "alpha", "gamma"]);
    expect(saved.widgets).toMatchObject({
      beta: { x: 0, y: 0, w: 6, h: 3 },
      alpha: { x: 0, y: 3, w: 6, h: 3 },
    });
  });

  it("hides and re-shows a widget from the picker", async () => {
    const save = vi.fn(async (l: HomeLayout) => l as never);
    render(<Harness save={save} />);
    await screen.findByRole("heading", { name: "Alpha" });
    fireEvent.click(screen.getByRole("button", { name: "Customize" }));

    const picker = screen.getByRole("group", { name: /customize dashboard/i });
    fireEvent.click(within(picker).getByRole("checkbox", { name: /beta/i }));
    expect(screen.queryByRole("heading", { name: "Beta" })).not.toBeInTheDocument();

    await waitFor(() => expect(save).toHaveBeenCalled());
    const calls = save.mock.calls;
    expect(calls[calls.length - 1][0].hidden).toEqual(["beta"]);
  });

  it("says the dashboard is empty when every widget is hidden", async () => {
    render(<Harness load={async () => ({ order: ["alpha", "beta", "gamma"], hidden: ["alpha", "beta", "gamma"] })} />);
    expect(await screen.findByText(/Your dashboard is empty/)).toBeInTheDocument();
  });

  it("offers s/e/se resize handles on each cell, only in customize mode", async () => {
    render(<Harness />);
    await screen.findByRole("heading", { name: "Alpha" });
    const outside = screen.getByRole("heading", { name: "Alpha" }).closest(".dashboard-cell") as HTMLElement;
    // not customizing: the engine hides the handles (react-resizable-hide)
    expect(outside.querySelector(".react-resizable-handle-se")).not.toBeNull(); // element exists…
    expect(outside.className).toContain("react-resizable-hide"); // …but is display:none

    fireEvent.click(screen.getByRole("button", { name: "Customize" }));
    const cell = screen.getByRole("heading", { name: "Alpha" }).closest(".dashboard-cell") as HTMLElement;
    expect(cell.className).not.toContain("react-resizable-hide");
    for (const axis of ["s", "e", "se"]) {
      expect(cell.querySelector(`.react-resizable-handle-${axis}`)).not.toBeNull();
    }
  });

  it("resizes a cell by dragging the corner handle and saves the new span", async () => {
    const save = vi.fn(async (l: HomeLayout) => l as never);
    render(<Harness save={save} />);
    await screen.findByRole("heading", { name: "Alpha" });
    fireEvent.click(screen.getByRole("button", { name: "Customize" }));

    const cell = screen.getByRole("heading", { name: "Alpha" }).closest(".dashboard-cell") as HTMLElement;
    expect(cell.dataset.h).toBe("3");
    const handle = cell.querySelector(".react-resizable-handle-se") as HTMLElement;

    // jsdom has no layout, but the engine computes spans from the pointer
    // delta against the fixed 1200px grid: +400px y = +4 rows (88+16px each)
    fireEvent.mouseDown(handle, { bubbles: true, cancelable: true, clientX: 1000, clientY: 100, button: 0 });
    fireEvent.mouseMove(document, { bubbles: true, cancelable: true, clientX: 1000, clientY: 500 });
    fireEvent.mouseUp(document, { bubbles: true, cancelable: true, clientX: 1000, clientY: 500, button: 0 });

    expect(cell.dataset.h).toBe("7");
    await waitFor(() => expect(save).toHaveBeenCalled());
    const calls = save.mock.calls;
    expect(calls[calls.length - 1][0].widgets?.alpha).toMatchObject({ x: 0, y: 0, w: 6, h: 7 });
  });

  it("narrows a full-width cell by dragging the right-edge handle", async () => {
    const save = vi.fn(async (l: HomeLayout) => l as never);
    render(<Harness save={save} />);
    await screen.findByRole("heading", { name: "Alpha" });
    fireEvent.click(screen.getByRole("button", { name: "Customize" }));

    const cell = screen.getByRole("heading", { name: "Alpha" }).closest(".dashboard-cell") as HTMLElement;
    expect(cell.dataset.w).toBe("6");
    const handle = cell.querySelector(".react-resizable-handle-e") as HTMLElement;

    // -400px x = -2 cols (202.67px per col at 1200px wide)
    fireEvent.mouseDown(handle, { bubbles: true, cancelable: true, clientX: 1200, clientY: 100, button: 0 });
    fireEvent.mouseMove(document, { bubbles: true, cancelable: true, clientX: 800, clientY: 100 });
    fireEvent.mouseUp(document, { bubbles: true, cancelable: true, clientX: 800, clientY: 100, button: 0 });

    expect(cell.dataset.w).toBe("4");
    await waitFor(() => expect(save).toHaveBeenCalled());
    const calls = save.mock.calls;
    expect(calls[calls.length - 1][0].widgets?.alpha).toMatchObject({ w: 4, h: 3 });
  });

  it("rolls back and complains when the save fails", async () => {
    const save = vi.fn(async () => {
      throw new Error("500");
    });
    render(<Harness save={save} />);
    await screen.findByRole("heading", { name: "Alpha" });
    fireEvent.click(screen.getByRole("button", { name: "Customize" }));
    fireEvent.click(screen.getByRole("button", { name: "Hide Beta" }));
    expect(screen.queryByRole("heading", { name: "Beta" })).not.toBeInTheDocument();

    expect(await screen.findByRole("heading", { name: "Beta" })).toBeInTheDocument();
    expect(toast.error).toHaveBeenCalledWith(expect.stringMatching(/dashboard layout/i));
  });
});
