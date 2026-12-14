import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SeriesDetail } from "../../types";

vi.mock("../../api", () => ({
  api: {
    seriesDetail: vi.fn(),
    games: vi.fn(),
  },
}));

const authState = vi.hoisted(() => ({ isAdmin: true }));
vi.mock("../../lib/auth", () => ({
  useAuth: () => ({ user: { id: 1, username: "parent", is_admin: authState.isAdmin } }),
}));

vi.mock("../../lib/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn(), achievement: vi.fn() }),
}));

// imported after the mocks so the page picks up the stubs (same pattern as HomePage.test.tsx)
const { api } = await import("../../api");
const { SeriesDetailPage } = await import("./SeriesDetailPage");

const detail: SeriesDetail = {
  id: 1,
  name: "Sagas",
  slug: "sagas",
  description: "God games",
  icon_url: null,
  hero_url: null,
  game_count: 2,
  completed_count: 1,
  total_earned: 15,
  total_possible: 20,
  completion_pct: 75,
  games: [
    {
      game_key: 500,
      platform_game_id: 9,
      name: "God of War",
      icon_url: null,
      sgdb_cover_url: null,
      igdb_cover_url: null,
      // merged from the steam + psn rows server-side
      platforms: ["psn", "steam"],
      members: [
        { platform_game_id: 9, platform: "psn", psn_console: "PS5", completion_pct: 100 },
        { platform_game_id: 8, platform: "steam", psn_console: null, completion_pct: 40 },
      ],
      order_index: 0,
      entry_types: ["main", "remake"],
      earned_achievements: 10,
      total_achievements: 10,
      completion_pct: 100,
      playtime_minutes: 600,
      last_played_at: "2026-11-20T10:00:00Z",
    },
    {
      game_key: 42,
      platform_game_id: 10,
      name: "Solo Game",
      icon_url: null,
      sgdb_cover_url: null,
      igdb_cover_url: null,
      platforms: ["steam"],
      members: [{ platform_game_id: 10, platform: "steam", psn_console: null, completion_pct: 50 }],
      order_index: 1,
      entry_types: ["spin-off"],
      earned_achievements: 5,
      total_achievements: 10,
      completion_pct: 50,
      playtime_minutes: 120,
      last_played_at: null,
    },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/series/sagas"]}>
      <Routes>
        <Route path="/series/:slug" element={<SeriesDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  authState.isAdmin = true;
});

describe("SeriesDetailPage", () => {
  it("renders the header aggregates and the ordered game rows with their tags", async () => {
    vi.mocked(api.seriesDetail).mockResolvedValue(detail);
    renderPage();

    expect(await screen.findByText("Sagas")).toBeTruthy();
    expect(screen.getByText("God games")).toBeTruthy();
    expect(screen.getByText("1/2")).toBeTruthy(); // games completed
    expect(screen.getByText("15/20")).toBeTruthy(); // achievements
    // series completion appears in the StatTile value and its ring
    expect(screen.getAllByText("75%").length).toBeGreaterThanOrEqual(1);

    // ordered by order_index: God of War first, merged platforms shown
    const names = screen.getAllByText(/God of War|Solo Game/);
    expect(names[0].textContent).toBe("God of War");
    expect(screen.getByText("10/10")).toBeTruthy();
    expect(screen.getByText("5/10")).toBeTruthy();
    // row pct + the psn deck member's pct both read 100%
    expect(screen.getAllByText("100%").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("50%")).toBeTruthy();
    // merged deck rows show the per-console badges like the Games tab (PS5
    // stands alone, not "PlayStation"), with per-platform completion
    expect(screen.getByText("PS5")).toBeTruthy();
    expect(screen.getByLabelText("PlayStation 100%")).toBeTruthy();
    expect(screen.getByLabelText("Steam 40%")).toBeTruthy();
    // admin rows render every tag as a toggle button (2 rows -> 2 toggles per label)
    expect(screen.getAllByTitle(/tag Main$/)).toHaveLength(2);
    expect(screen.getAllByTitle(/tag Remake$/)).toHaveLength(2);
  });

  it("filters the game rows by entry type when a filter chip is clicked", async () => {
    vi.mocked(api.seriesDetail).mockResolvedValue(detail);
    renderPage();
    await screen.findByText("Sagas");

    fireEvent.click(screen.getByRole("button", { name: "Filter by Remake" }));
    await waitFor(() => {
      expect(api.seriesDetail).toHaveBeenCalledWith("sagas", "remake");
    });
  });

  it("shows admin controls to admins only", async () => {
    vi.mocked(api.seriesDetail).mockResolvedValue(detail);
    authState.isAdmin = true;
    const { unmount } = renderPage();
    expect(await screen.findByRole("button", { name: /add game/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /edit/i })).toBeTruthy();
    unmount();

    authState.isAdmin = false;
    renderPage();
    await screen.findByText("Sagas");
    expect(screen.queryByRole("button", { name: /add game/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /edit/i })).toBeNull();
  });

  it("shows a not-found state for an unknown slug", async () => {
    vi.mocked(api.seriesDetail).mockRejectedValue(new Error("404 Series not found"));
    renderPage();
    expect(await screen.findByText(/series not found/i)).toBeTruthy();
  });
});
