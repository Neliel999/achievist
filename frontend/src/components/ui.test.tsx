import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Button, ProgressBar, ProgressRing, SectionHeading, Segmented, StatTile, Surface, Tag } from "./ui";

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
