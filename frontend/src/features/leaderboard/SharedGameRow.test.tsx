import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SharedGame, SharedGamePlayer } from "../../types";
import { SharedGameRow } from "./SharedGameRow";

const player = (over: Partial<SharedGamePlayer> = {}): SharedGamePlayer => ({
  avatar_url: null,
  completion_pct: 50,
  display_name: "Alice",
  earned: 5,
  last_played_at: null,
  total: 10,
  user_id: 1,
  username: "alice",
  ...over,
});

const game = (over: Partial<SharedGame> = {}): SharedGame => ({
  icon_url: null,
  last_activity: null,
  name: "Hades",
  platform: "steam",
  platform_game_id: 7,
  players: [player()],
  sgdb_cover_url: null,
  ...over,
});

describe("SharedGameRow", () => {
  it("renders the game name, platform label and per-player progress", () => {
    const { container } = render(
      <SharedGameRow
        game={game({
          players: [
            player({ user_id: 2, display_name: "Bob", completion_pct: 40, earned: 4, total: 10 }),
            player({ user_id: 1, display_name: "Alice", completion_pct: 90, earned: 9, total: 10 }),
          ],
        })}
        onCompare={vi.fn()}
      />,
    );

    expect(screen.getByText("Hades")).toBeInTheDocument();
    expect(screen.getByText("Steam")).toBeInTheDocument();
    expect(screen.getByText("4/10")).toBeInTheDocument();
    expect(screen.getByText("9/10")).toBeInTheDocument();
    // the leader is players[0] as delivered (not re-sorted by pct)
    expect(container.querySelectorAll(".bg-amber-400")).toHaveLength(1);
    expect(container.querySelectorAll(".bg-accent")).toHaveLength(1);
    expect((container.querySelector(".bg-amber-400") as HTMLElement).style.width).toBe("40%");
    expect(screen.getByText("Bob").querySelector("svg")).not.toBeNull();
    expect(screen.getByText("Alice").querySelector("svg")).toBeNull();
  });

  it("does not crown a leader with zero completion or a single player", () => {
    const zeroLeader = render(
      <SharedGameRow
        game={game({
          players: [
            player({ user_id: 2, display_name: "Bob", completion_pct: 0 }),
            player({ user_id: 1, display_name: "Alice", completion_pct: 50 }),
          ],
        })}
        onCompare={vi.fn()}
      />,
    );
    expect(zeroLeader.container.querySelectorAll(".bg-amber-400")).toHaveLength(0);
    expect(screen.getByText("Bob").querySelector("svg")).toBeNull();
    zeroLeader.unmount();

    render(
      <SharedGameRow
        game={game({ players: [player({ display_name: "Solo", completion_pct: 60 })] })}
        onCompare={vi.fn()}
      />,
    );
    expect(screen.getByText("Solo").querySelector("svg")).toBeNull();
  });

  it("clamps progress bar widths to 100%", () => {
    const { container } = render(
      <SharedGameRow game={game({ players: [player({ completion_pct: 150 })] })} onCompare={vi.fn()} />,
    );
    expect((container.querySelector(".bg-amber-400") as HTMLElement).style.width).toBe("100%");
  });

  it("shows the cover when present, falling back to the icon, then the pad glyph", () => {
    const withCover = render(
      <SharedGameRow
        game={game({ sgdb_cover_url: "https://example.com/cover.jpg", icon_url: "https://example.com/icon.png" })}
        onCompare={vi.fn()}
      />,
    );
    expect(withCover.container.querySelector("img")?.getAttribute("src")).toBe("https://example.com/cover.jpg");
    withCover.unmount();

    const withIcon = render(
      <SharedGameRow game={game({ icon_url: "https://example.com/icon.png" })} onCompare={vi.fn()} />,
    );
    expect(withIcon.container.querySelector("img")?.getAttribute("src")).toBe("https://example.com/icon.png");
    withIcon.unmount();

    const bare = render(<SharedGameRow game={game()} onCompare={vi.fn()} />);
    expect(bare.container.querySelector("img")).toBeNull();
    expect(bare.container.querySelectorAll("svg")).toHaveLength(1);
  });

  it("calls onCompare when the card is clicked", () => {
    const onCompare = vi.fn();
    render(<SharedGameRow game={game()} onCompare={onCompare} />);

    fireEvent.click(screen.getByRole("button"));

    expect(onCompare).toHaveBeenCalledTimes(1);
  });
});
