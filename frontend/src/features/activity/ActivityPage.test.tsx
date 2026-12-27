import { act, render, screen } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Activity } from "../../types";

vi.mock("../../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    activity: vi.fn(),
    familyActivity: vi.fn(),
  },
}));

// imported after the mock so ActivityPage picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { ActivityPage } = await import("./ActivityPage.tsx");

const activity: Activity = {
  current_streak: 4,
  longest_streak: 9,
  total_playtime_minutes: 150,
  heatmap: [{ day: "2026-12-01", count: 2 }],
  feed: [
    {
      platform_game_id: 7,
      platform: "steam",
      name: "Some Game",
      cover_url: null,
      count: 3,
      icons: [],
      day: "2026-12-01",
    },
  ],
};

function setup() {
  return render(
    <MemoryRouter>
      <ActivityPage />
    </MemoryRouter>,
    { wrapper: createQueryWrapper() },
  );
}

beforeEach(() => vi.clearAllMocks());

describe("ActivityPage", () => {
  it("renders the stats, heatmap and recent activity feed", async () => {
    vi.mocked(api.activity).mockResolvedValue(activity);

    setup();

    expect(await screen.findByText("Some Game")).toBeInTheDocument();
    expect(screen.getByText("Current streak (days)")).toBeInTheDocument();
    expect(screen.getByText("Longest streak (days)")).toBeInTheDocument();
    expect(screen.getByText("Unlock activity")).toBeInTheDocument();
    expect(screen.queryByText("Loading activity…")).not.toBeInTheDocument();
  });

  it("shows an explicit error state instead of loading forever when the request fails", async () => {
    vi.mocked(api.activity).mockRejectedValue(new ApiError(500, "Activity unavailable"));

    setup();

    expect(await screen.findByText("Activity unavailable")).toBeInTheDocument();
    expect(screen.getByText("Could not load activity")).toBeInTheDocument();
    expect(screen.queryByText("Loading activity…")).not.toBeInTheDocument();
  });

  it("keeps the cached activity on screen when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    vi.mocked(api.activity).mockResolvedValue(activity);
    render(
      <MemoryRouter>
        <ActivityPage />
      </MemoryRouter>,
      { wrapper: createQueryWrapper(client) },
    );
    expect(await screen.findByText("Some Game")).toBeInTheDocument();

    vi.mocked(api.activity).mockRejectedValueOnce(new ApiError(500, "activity down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["activity"] });
    });

    expect(screen.getByText("Some Game")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("activity down")).not.toBeInTheDocument();
  });
});
