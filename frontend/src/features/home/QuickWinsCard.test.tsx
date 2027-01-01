import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { QuickWinItem } from "./hooks";
import { QuickWinsCard } from "./QuickWinsCard";

const item = (over: Partial<QuickWinItem> = {}): QuickWinItem => ({
  platform_game_id: 42,
  name: "Some Game",
  platform: "steam",
  icon_url: null,
  earned_achievements: 7,
  total_achievements: 10,
  completion_pct: 70,
  remaining: 3,
  ...over,
});

describe("QuickWinsCard", () => {
  it("renders each game with its completion, platform and remaining achievements", () => {
    render(<QuickWinsCard items={[item()]} onOpenGame={vi.fn()} />);

    expect(screen.getByText("Quick wins")).toBeInTheDocument();
    expect(screen.getByText("Some Game")).toBeInTheDocument();
    expect(screen.getByText("Steam")).toBeInTheDocument();
    expect(screen.getByText("3 left")).toBeInTheDocument();
    expect(screen.getByText("70%")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Some Game completion" })).toHaveAttribute(
      "aria-valuenow",
      "70",
    );
  });

  it("rounds the completion percentage shown next to the remaining count", () => {
    render(
      <QuickWinsCard items={[item({ completion_pct: 66.6, remaining: 2 })]} onOpenGame={vi.fn()} />,
    );

    expect(screen.getByText("67%")).toBeInTheDocument();
    expect(screen.getByText("2 left")).toBeInTheDocument();
  });

  it("calls onOpenGame with the clicked game's platform_game_id", async () => {
    const onOpenGame = vi.fn();
    render(<QuickWinsCard items={[item({ platform_game_id: 7 })]} onOpenGame={onOpenGame} />);

    await userEvent.click(screen.getByRole("button", { name: /Some Game/ }));

    expect(onOpenGame).toHaveBeenCalledWith(7);
  });
});
