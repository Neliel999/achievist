import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ChaseListItem } from "../../types";
import { ChaseListCard } from "./ChaseListCard";

const item = (over: Partial<ChaseListItem> = {}): ChaseListItem => ({
  platform_game_id: 1,
  platform_ach_id: "a",
  name: "Some Achievement",
  icon_url: null,
  rarity_pct: 4.2,
  game_name: "Some Game",
  platform: "steam",
  ...over,
});

describe("ChaseListCard", () => {
  it("renders items in the given order with their game, platform and rarity", () => {
    render(
      <ChaseListCard
        items={[
          item({ platform_ach_id: "a", name: "Rarest", rarity_pct: 0.5 }),
          item({ platform_ach_id: "b", name: "Less rare", rarity_pct: 30 }),
        ]}
        onOpenGame={vi.fn()}
        onSeeRarestLocked={vi.fn()}
      />,
    );

    expect(screen.getByText("Chase list")).toBeInTheDocument();
    expect(screen.getAllByText(/Rarest|Less rare/).map((n) => n.textContent)).toEqual([
      "Rarest",
      "Less rare",
    ]);
    expect(screen.getAllByText(/Some Game · Steam/)).toHaveLength(2);
    expect(screen.getByText("0.5%")).toBeInTheDocument();
    expect(screen.getByText("30%")).toBeInTheDocument();
  });

  it("calls onOpenGame with the clicked item's platform_game_id", async () => {
    const onOpenGame = vi.fn();
    render(
      <ChaseListCard
        items={[item({ platform_game_id: 9, name: "Some Achievement" })]}
        onOpenGame={onOpenGame}
        onSeeRarestLocked={vi.fn()}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /Some Achievement/ }));

    expect(onOpenGame).toHaveBeenCalledWith(9);
  });

  it("calls onSeeRarestLocked from the whole-library link", async () => {
    const onSeeRarestLocked = vi.fn();
    render(
      <ChaseListCard
        items={[item()]}
        onOpenGame={vi.fn()}
        onSeeRarestLocked={onSeeRarestLocked}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /see rarest locked/i }));

    expect(onSeeRarestLocked).toHaveBeenCalledTimes(1);
  });
});
