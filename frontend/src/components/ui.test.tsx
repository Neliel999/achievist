import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  BUTTON_SKINS,
  Button,
  ProgressBar,
  ProgressRing,
  RarityBar,
  SectionHeading,
  Segmented,
  StatTile,
  SURFACE_SKINS,
  Surface,
  Tag,
} from "./ui";

/**
 * Contract tests for the shared primitives: these are what every page now
 * builds on, so their aria/behavior contract is locked here.
 */
describe("ProgressBar", () => {
  it("carries the progressbar role with clamped aria values", () => {
    render(<ProgressBar pct={42} label="Completion" />);
    const bar = screen.getByRole("progressbar", { name: "Completion" });
    expect(bar.getAttribute("aria-valuenow")).toBe("42");
    expect(bar.getAttribute("aria-valuemin")).toBe("0");
    expect(bar.getAttribute("aria-valuemax")).toBe("100");
  });

  it("clamps out-of-range percentages", () => {
    const { rerender } = render(<ProgressBar pct={150} />);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
    rerender(<ProgressBar pct={-5} />);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("0");
  });

  it("renders the fill at the clamped width", () => {
    const { container } = render(<ProgressBar pct={150} />);
    const fill = container.firstElementChild!.firstElementChild as HTMLElement;
    expect(fill.style.width).toBe("100%");
  });
});

describe("ProgressRing", () => {
  const arc = (container: HTMLElement) =>
    container.querySelector('circle[stroke^="url(#"]') as SVGCircleElement;

  it("paints the gradient stops from the accent CSS vars, not hardcoded hex", () => {
    const { container } = render(<ProgressRing pct={40} />);
    const stops = Array.from(container.querySelectorAll("stop"));
    expect(stops).toHaveLength(2);
    expect(stops[0].style.stopColor).toBe("var(--color-accent)");
    expect(stops[1].style.stopColor).toBe("var(--color-accent-violet)");
    for (const stop of stops) {
      expect(stop.getAttribute("stop-color")).toBeNull();
      expect(stop.getAttribute("style") ?? "").not.toMatch(/#[0-9a-f]{3,8}/i);
    }
  });

  it("clamps out-of-range pct into a full or empty ring via the dash offset", () => {
    const { container, rerender } = render(<ProgressRing pct={150} />);
    const circumference = Number(arc(container).getAttribute("stroke-dasharray"));
    expect(circumference).toBeGreaterThan(0);
    expect(Number(arc(container).getAttribute("stroke-dashoffset"))).toBe(0);
    rerender(<ProgressRing pct={-20} />);
    expect(Number(arc(container).getAttribute("stroke-dashoffset"))).toBeCloseTo(circumference, 10);
  });

  it("derives dasharray and offset from size/stroke and the clamped pct", () => {
    const size = 80;
    const stroke = 8;
    const { container } = render(<ProgressRing pct={25} size={size} stroke={stroke} />);
    const circumference = 2 * Math.PI * ((size - stroke) / 2);
    const ring = arc(container);
    expect(Number(ring.getAttribute("stroke-dasharray"))).toBeCloseTo(circumference, 10);
    expect(Number(ring.getAttribute("stroke-dashoffset"))).toBeCloseTo(circumference * (1 - 25 / 100), 10);
  });
});

describe("RarityBar", () => {
  const segments = [
    { label: "Rare", count: 95, color: "#f0b429" },
    { label: "Common", count: 5, color: "#38bdf8" },
  ];

  it("renders nothing when the total count is 0", () => {
    const { container } = render(<RarityBar segments={[{ label: "Common", count: 0, color: "#38bdf8" }]} />);
    expect(container.firstChild).toBeNull();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("exposes the per-tier counts as the img aria-label", () => {
    render(<RarityBar segments={segments} />);
    expect(screen.getByRole("img", { name: "Rarity breakdown — Rare: 95, Common: 5" })).toBeInTheDocument();
  });

  it("sizes each segment by its share of the total", () => {
    render(<RarityBar segments={segments} />);
    const bar = screen.getByRole("img");
    expect(within(bar).getByTitle("Rare: 95").style.width).toBe("95%");
    expect(within(bar).getByTitle("Common: 5").style.width).toBe("5%");
  });

  it("drops the inner count below minLabelPct but keeps it in the legend", () => {
    render(<RarityBar segments={segments} />); // default minLabelPct = 9; Common is 5%
    const bar = screen.getByRole("img");
    expect(within(bar).getByText("95")).toBeInTheDocument();
    expect(within(bar).queryByText("5")).toBeNull();
    expect(screen.getAllByText("5")).toHaveLength(1); // legend only
  });

  it("shows the inner count once the segment clears a custom minLabelPct", () => {
    render(<RarityBar segments={segments} minLabelPct={4} />);
    expect(within(screen.getByRole("img")).getByText("5")).toBeInTheDocument();
    expect(screen.getAllByText("5")).toHaveLength(2); // segment + legend
  });
});

describe("Surface", () => {
  it("applies the skin per variant", () => {
    const { container, rerender } = render(<Surface variant="solid" data-testid="s" />);
    expect(container.firstElementChild!.className).toContain("bg-ink-850");
    rerender(<Surface variant="glass" data-testid="s" />);
    expect(container.firstElementChild!.className).toContain("backdrop-blur-md");
    rerender(<Surface variant="accent" data-testid="s" />);
    expect(container.firstElementChild!.className).toContain("bg-accent/10");
  });

  it("locks the current skin values, not just the wiring", () => {
    expect(SURFACE_SKINS).toMatchInlineSnapshot(`
      {
        "accent": "border-accent/30 bg-accent/10",
        "accent-strong": "border-accent/60 bg-ink-850 ring-1 ring-accent/25",
        "glass": "border-line/50 bg-ink-850/45 backdrop-blur-md",
        "raised": "border-line bg-ink-800",
        "solid": "border-line bg-ink-850",
      }
    `);
  });

  it.each(Object.keys(SURFACE_SKINS))("applies the %s skin verbatim on top of the base classes", (variant) => {
    const { container } = render(<Surface variant={variant as keyof typeof SURFACE_SKINS} data-testid="s" />);
    const el = container.firstElementChild!;
    expect(el.className).toContain("rounded-card");
    expect(el.className).toContain("border");
    expect(el.className).toContain(SURFACE_SKINS[variant]);
  });

  it("adds hover-lift only when hover is set", () => {
    const { container, rerender } = render(<Surface data-testid="s" />);
    expect(container.firstElementChild!.className).not.toContain("hover-lift");
    rerender(<Surface hover data-testid="s" />);
    expect(container.firstElementChild!.className).toContain("hover-lift");
  });

  it("renders as a button when as=\"button\" and forwards props", () => {
    render(<Surface as="button" onClick={() => {}} aria-pressed data-testid="s" />);
    const el = screen.getByTestId("s");
    expect(el.tagName).toBe("BUTTON");
    expect(el.getAttribute("aria-pressed")).toBe("true");
  });
});

describe("Button", () => {
  it("renders a native button with the primary skin", () => {
    render(<Button>Sync all</Button>);
    const btn = screen.getByRole("button", { name: "Sync all" });
    expect(btn.className).toContain("from-accent");
    expect(btn.className).toContain("shadow-glow");
  });

  it("locks the current skin values, not just the wiring", () => {
    expect(BUTTON_SKINS).toMatchInlineSnapshot(`
      {
        "ghost": "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line/50 bg-ink-900/50 px-3 py-1.5 text-xs font-medium text-muted backdrop-blur-sm transition hover:border-accent/30 hover:text-slate-200 disabled:opacity-50",
        "primary": "inline-flex items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-accent to-accent-violet px-4 py-2 text-sm font-semibold text-white shadow-glow transition hover:from-accent/90 hover:to-accent-violet/90 disabled:opacity-60",
      }
    `);
  });

  it.each(Object.keys(BUTTON_SKINS))("applies the %s skin verbatim", (variant) => {
    render(<Button variant={variant as keyof typeof BUTTON_SKINS}>Go</Button>);
    expect(screen.getByRole("button", { name: "Go" }).className).toContain(BUTTON_SKINS[variant]);
  });

  it("appends caller layout classes after the skin", () => {
    render(<Button className="w-full">Go</Button>);
    const btn = screen.getByRole("button", { name: "Go" });
    expect(btn.className).toContain(BUTTON_SKINS.primary);
    expect(btn.className.endsWith(" w-full")).toBe(true);
  });
});

describe("StatTile", () => {
  const tile = (over: { ringPct?: number; label?: string } = {}) => (
    <StatTile
      label={over.label ?? "Perfect games"}
      value="3"
      icon={<span aria-hidden="true">*</span>}
      ringPct={over.ringPct}
    />
  );

  it("truncates both the value and the label so narrow tiles ellipsize", () => {
    render(tile());

    // Two columns on a phone give a ~160px tile: without truncate the caps
    // label wraps to a second line ("PERFECT / GAMES"), which is what the
    // beta tester saw in the profile header.
    const label = screen.getByText("Perfect games");
    expect(label.className).toContain("truncate");
    expect(label.getAttribute("title")).toBe("Perfect games");
    expect(screen.getByText("3").className).toContain("truncate");
    expect(label.className).toContain("uppercase");
  });

  it("draws no ring unless ringPct is given", () => {
    render(tile());

    expect(document.querySelector("linearGradient")).toBeNull();
    expect(document.querySelector('circle[stroke^="url(#"]')).toBeNull();
  });

  it("draws the ring with the percentage in its centre when ringPct is given", () => {
    render(tile({ ringPct: 40 }));

    expect(document.querySelector("linearGradient")).not.toBeNull();
    expect(document.querySelector('circle[stroke^="url(#"]')).not.toBeNull();
    expect(screen.getByText("40%")).toBeInTheDocument();
  });
});

describe("Segmented", () => {
  it("renders a named group whose buttons expose aria-pressed", () => {
    render(
      <Segmented
        label="View"
        options={[
          { value: "list", label: "List" },
          { value: "grid", label: "Grid" },
        ]}
        value="grid"
        onChange={() => {}}
      />,
    );
    const group = screen.getByRole("group", { name: "View" });
    const list = screen.getByRole("button", { name: "List" });
    const grid = screen.getByRole("button", { name: "Grid" });
    expect(group.contains(list)).toBe(true);
    expect(group.contains(grid)).toBe(true);
    expect(list.getAttribute("aria-pressed")).toBe("false");
    expect(grid.getAttribute("aria-pressed")).toBe("true");
  });

  it("calls onChange with the clicked option's value", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <Segmented
        label="Sort games"
        options={[
          { value: "recent", label: "Recent" },
          { value: "name", label: "Name" },
        ]}
        value="recent"
        onChange={onChange}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Name" }));
    expect(onChange).toHaveBeenCalledWith("name");
  });
});

describe("Tag / SectionHeading", () => {
  it("Tag renders its children", () => {
    render(<Tag size="xs">PS5</Tag>);
    expect(screen.getByText("PS5")).toBeTruthy();
  });

  it("SectionHeading renders the requested heading level", () => {
    render(<SectionHeading as="h1">Home</SectionHeading>);
    expect(screen.getByRole("heading", { level: 1, name: "Home" })).toBeTruthy();
  });
});
