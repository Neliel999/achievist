import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  FamilyUnlockEvent,
  LeaderboardEntry,
  LeaderboardResponse,
  SharedGame,
  SharedGamesResponse,
} from "../../types";

vi.mock("../../api", () => ({
  // The pages do `instanceof ApiError` to surface the server's `detail`
  // message, so the mock exports the same class object they import.
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    leaderboard: vi.fn(),
    sharedGames: vi.fn(),
    familyActivity: vi.fn(),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { api, ApiError } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { LeaderboardPage } = await import("./LeaderboardPage");

const entry = (over: Partial<LeaderboardEntry> = {}): LeaderboardEntry => ({
  achievements_unlocked: 12,
  achievist_points: 420,
  avatar_url: null,
  display_name: "Alice",
  games_completed: 1,
  games_played: 3,
  milestone_points: 50,
  user_id: 1,
  username: "alice",
  ...over,
});

const board = (entries: LeaderboardEntry[] = [entry()]): LeaderboardResponse => ({
  entries,
  you_share: true,
});

const sharedGame = (over: Partial<SharedGame> = {}): SharedGame => ({
  icon_url: null,
  last_activity: null,
  name: "Hades",
  platform: "steam",
  platform_game_id: 7,
  players: [
    {
      avatar_url: null,
      completion_pct: 80,
      display_name: "Alice",
      earned: 8,
      last_played_at: null,
      total: 10,
      user_id: 1,
      username: "alice",
    },
    {
      avatar_url: null,
      completion_pct: 50,
      display_name: "Bob",
      earned: 5,
      last_played_at: null,
      total: 10,
      user_id: 2,
      username: "bob",
    },
  ],
  sgdb_cover_url: null,
  ...over,
});

const sharedGames = (games: SharedGame[] = [sharedGame()]): SharedGamesResponse => ({
  games,
  you_share: true,
});

const event = (name: string, at: string): FamilyUnlockEvent => ({
  achievement_name: name,
  avatar_url: null,
  display_name: null,
  game_name: "Some Game",
  icon_url: null,
  is_you: false,
  platform: "steam",
  platform_game_id: 1,
  points: 10,
  unlocked_at: at,
  user_id: 2,
  username: "bob",
});

function setup() {
  return render(
    <MemoryRouter>
      <LeaderboardPage />
    </MemoryRouter>,
    { wrapper: createQueryWrapper() },
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.leaderboard).mockResolvedValue(board());
  vi.mocked(api.sharedGames).mockResolvedValue(sharedGames());
  vi.mocked(api.familyActivity).mockResolvedValue({ you_share: true, events: [] });
});

describe("LeaderboardPage data", () => {
  it("renders the leaderboard and shared games once loaded", async () => {
    setup();

    // Alice is on the leaderboard row and in the shared game's player list
    expect(await screen.findAllByText("Alice")).toHaveLength(2);
    expect(await screen.findByText("Hades")).toBeInTheDocument();
  });

  it("renders an error message when the leaderboard request fails", async () => {
    vi.mocked(api.leaderboard).mockRejectedValue(new ApiError(500, "leaderboard down"));

    setup();

    expect(await screen.findByText("leaderboard down")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
  });

  it("renders an error message when the shared-games request fails", async () => {
    vi.mocked(api.sharedGames).mockRejectedValue(new ApiError(503, "games unavailable"));

    setup();

    expect(await screen.findByText("games unavailable")).toBeInTheDocument();
  });

  it("renders the accumulated family-activity feed newest-first", async () => {
    vi.mocked(api.familyActivity).mockResolvedValue({
      you_share: true,
      events: [event("Old unlock", "2026-12-01T00:00:00Z"), event("Newer unlock", "2026-12-02T00:00:00Z")],
    });

    setup();

    const names = (await screen.findAllByText(/^(Old unlock|Newer unlock)$/)).map((el) => el.textContent);
    expect(names).toEqual(["Newer unlock", "Old unlock"]);
  });
});
