import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { RecapResponse } from "../types";

vi.mock("../api", () => ({
  api: {
    recap: vi.fn(),
    refreshRecap: vi.fn(),
  },
}));

vi.mock("../lib/auth", () => ({
  useAuth: () => ({
    user: { id: 1, username: "tester", display_name: "Tester", avatar_url: null, is_admin: true },
  }),
}));

// imported after the mocks so RecapPage picks up the stubs
// (vi.mock is hoisted; a static import would bind the real modules first)
const { api } = await import("../api");
const { RecapPage } = await import("./RecapPage");

const { ToastProvider } = await import("../components/Toast");
const YEAR = 2026;
const recap = (over: Partial<RecapResponse> = {}): RecapResponse => ({
  year: YEAR,
  cached: false,
  generated_at: "2026-11-30T12:00:00+00:00",
  coverage: {
    unlocked_total: 12,
    unlocked_with_timestamp: 10,
    counted_in_year: 10,
    missing_timestamp: 2,
  },
  totals: { unlocks: 10, points: 120, games_played: 3, mastered_total: 1 },
  platforms: [
    { platform: "steam", unlocks: 7 },
    { platform: "xbox", unlocks: 3 },
  ],
  monthly: Array.from({ length: 12 }, (_, i) => ({ month: i + 1, unlocks: 0 })),
  top_games: [
    { platform_game_id: 1, name: "Alpha", platform: "steam", unlocks: 7, points: 70, cover_url: null },
  ],
  game_of_the_year: { platform_game_id: 1, name: "Alpha", platform: "steam", unlocks: 7, points: 70, cover_url: null },
  rarest: {
    achievement_id: 5,
    name: "Alpha One",
    game_name: "Alpha",
    platform: "steam",
    icon_url: null,
    rarity_pct: 0.5,
  },
  streak: { days: 3, start: "2026-03-05", end: "2026-03-07" },
  busiest_month: { month: 3, unlocks: 4 },
  hours: Array(24).fill(0),
  mastered_tier: { tier: "bronze", threshold: 1, next_threshold: 5 },
  ...over,
});

function setup(r?: RecapResponse) {
  if (r) vi.mocked(api.recap).mockResolvedValue(r);
  return render(
    <MemoryRouter initialEntries={[`/recap/${YEAR}`]}>
      <ToastProvider>
        <Routes>
          <Route path="/recap/:year" element={<RecapPage />} />
        </Routes>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => vi.clearAllMocks());

describe("RecapPage", () => {
  it("renders the opening card with the year and the user's name", async () => {
    setup(recap());
    expect(await screen.findByTestId("recap-card-0")).toHaveTextContent(String(YEAR));
    expect(screen.getByTestId("recap-card-0")).toHaveTextContent("Tester");
  });

  it("advances with ArrowRight and goes back with ArrowLeft", async () => {
    const user = userEvent.setup();
    setup(recap());
    await screen.findByTestId("recap-card-0");
    await user.keyboard("{ArrowRight}");
    expect(await screen.findByTestId("recap-card-1")).toBeInTheDocument();
    await user.keyboard("{ArrowLeft}");
    expect(await screen.findByTestId("recap-card-0")).toBeInTheDocument();
  });

  it("advances via the Next card tap zone and renders 6 progress segments", async () => {
    const user = userEvent.setup();
    setup(recap());
    await screen.findByTestId("recap-card-0");
    expect(document.querySelectorAll(".recap-progress-segment")).toHaveLength(6);
    await user.click(screen.getByRole("button", { name: "Next card" }));
    expect(await screen.findByTestId("recap-card-1")).toBeInTheDocument();
  });

  it("shows the coverage note when unlocks lack timestamps", async () => {
    setup(recap());
    await screen.findByTestId("recap-card-0");
    await userEvent.keyboard("{ArrowRight}");
    const card = await screen.findByTestId("recap-card-1");
    expect(card).toHaveTextContent("known unlock date");
    expect(card).toHaveTextContent("2 unlocks have no timestamp");
  });

  it("closing card links the server-rendered share PNG", async () => {
    const user = userEvent.setup();
    setup(recap());
    await screen.findByTestId("recap-card-0");
    for (let i = 0; i < 5; i++) await user.keyboard("{ArrowRight}");
    const card = await screen.findByTestId("recap-card-5");
    expect(card).toHaveTextContent(`${YEAR} wrapped`);
    const link = screen.getByRole("link", { name: /share card/i });
    expect(link).toHaveAttribute("href", `/api/recap/${YEAR}/share.png`);
    expect(link).toHaveAttribute("download", `${YEAR}-achievist-recap.png`);
  });

  it("shows an error state when the recap request fails", async () => {
    vi.mocked(api.recap).mockRejectedValue(new Error("boom"));
    setup();
    await waitFor(() => expect(screen.getByText(/could not load/i)).toBeInTheDocument());
  });
});
