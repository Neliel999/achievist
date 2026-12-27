import { act, render, screen } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { GameComparison } from "../../types";

vi.mock("../../api", () => ({
  // The page does `instanceof ApiError` to surface the server's `detail`
  // message, so the mock exports the same class object it imports.
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    compareGame: vi.fn(),
  },
}));

// imported after the mock so the module under test picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { GameComparePage } = await import("./GameComparePage");

const comparison: GameComparison = {
  game: {
    guide_url: null,
    icon_url: null,
    id: 7,
    name: "Hades",
    platform: "steam",
    sgdb_cover_url: null,
  },
  owners: [
    { avatar_url: null, display_name: "Alice", user_id: 1, username: "alice" },
    { avatar_url: null, display_name: "Bob", user_id: 2, username: "bob" },
  ],
  achievements: [
    {
      description: null,
      guide_url: null,
      icon_url: null,
      id: 11,
      name: "First Blood",
      per_user: [
        { unlocked: true, unlocked_at: "2026-01-01T00:00:00Z", user_id: 1 },
        { unlocked: false, unlocked_at: null, user_id: 2 },
      ],
      platform_ach_id: "ach-1",
      points: 10,
      rarity_pct: 25,
    },
  ],
};

function setup() {
  return render(
    <MemoryRouter initialEntries={["/leaderboard/games/7"]}>
      <Routes>
        <Route path="/leaderboard/games/:id" element={<GameComparePage />} />
      </Routes>
    </MemoryRouter>,
    { wrapper: createQueryWrapper() },
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("GameComparePage", () => {
  it("renders the comparison once loaded", async () => {
    vi.mocked(api.compareGame).mockResolvedValue(comparison);

    setup();

    expect(await screen.findByText("Hades")).toBeInTheDocument();
    expect(screen.getByText("First Blood")).toBeInTheDocument();
    expect(api.compareGame).toHaveBeenCalledWith(7);
  });

  it("renders an error message when the comparison request fails", async () => {
    vi.mocked(api.compareGame).mockRejectedValue(new ApiError(500, "comparison unavailable"));

    setup();

    expect(await screen.findByText("comparison unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
    // the full error must be announced to assistive tech
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("keeps the cached comparison on screen when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    vi.mocked(api.compareGame).mockResolvedValue(comparison);
    render(
      <MemoryRouter initialEntries={["/leaderboard/games/7"]}>
        <Routes>
          <Route path="/leaderboard/games/:id" element={<GameComparePage />} />
        </Routes>
      </MemoryRouter>,
      { wrapper: createQueryWrapper(client) },
    );
    expect(await screen.findByText("Hades")).toBeInTheDocument();

    vi.mocked(api.compareGame).mockRejectedValueOnce(new ApiError(500, "compare down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["compare-game", 7] });
    });

    expect(screen.getByText("Hades")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("compare down")).not.toBeInTheDocument();
  });
});
