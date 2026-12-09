import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Button, ProgressBar, SectionHeading, Surface, Tag } from "./ui";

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
