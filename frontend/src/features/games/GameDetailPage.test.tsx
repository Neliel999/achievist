import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Achievement, GameDetail } from "../../types";

vi.mock("../../api", () => ({
  // The page does `instanceof ApiError` to tell the 404 no-match case (prompt
  // for an alt title) from other failures (alert), so the mock must export
  // the same class object the page imports.
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
  api: {
    gameDetail: vi.fn(),
    gameAchievements: vi.fn(),
    refreshGuideLinks: vi.fn(),
    importExophaseCatalog: vi.fn(),
  },
}));

// GameDetailPage only reads `user.is_admin` (to gate the Exophase import), so
// the auth gate can be a stub rather than a mounted AuthGate + a login flow.
const { mockAuth } = vi.hoisted(() => ({ mockAuth: { isAdmin: false } }));
vi.mock("../../lib/auth", () => ({
  useAuth: () => ({
    user: {
      id: 1,
      username: "tester",
      display_name: null,
      avatar_url: null,
      is_admin: mockAuth.isAdmin,
    },
    logout: vi.fn(),
  }),
}));

// imported after the mocks so the page picks up the stubs
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { GameDetailPage } = await import("./GameDetailPage");

const game = (over: Partial<GameDetail> = {}): GameDetail => ({
  platform_game_id: 7,
  linked_account_id: 1,
  platform: "steam",
  platform_app_id: "app-7",
  name: "Some Game",
  icon_url: null,
  store_id: null,
  psn_console: null,
  sgdb_cover_url: null,
  guide_url: null,
  igdb_cover_url: null,
  playtime_minutes: 750, // "12h 30m"
  earned_achievements: 17,
  total_achievements: 42,
  completion_pct: 40.4, // rounds to 40
  last_played_at: "2026-02-01T12:00:00Z",
  hltb_main: 12,
  hltb_extra: 20,
  hltb_complete: 30,
  rarity_summary: [
    { tier: "Legendary", cnt: 1 },
    { tier: "Epic", cnt: 3 },
    { tier: "Rare", cnt: 8 },
    { tier: "Uncommon", cnt: 12 },
    { tier: "Common", cnt: 18 },
  ],
  total_points: 1234,
  portrait_cover_url: null,
  ...over,
});

const achievements: Achievement[] = [
  {
    platform_ach_id: "a1",
    name: "First Steps",
    description: null,
    icon_url: null,
    points: 10,
    rarity_pct: 41,
    guide_url: null,
    unlocked: true,
    unlocked_at: "2026-01-01T00:00:00Z",
  },
  {
    platform_ach_id: "a2",
    name: "Still Locked",
    description: null,
    icon_url: null,
    points: 50,
    rarity_pct: 2,
    guide_url: null,
    unlocked: false,
    unlocked_at: null,
  },
];

function setup({
  detail = game(),
  achs = achievements,
  detailError,
  achsError,
  client,
}: {
  detail?: GameDetail;
  achs?: Achievement[];
  detailError?: Error;
  achsError?: Error;
  /** inject to drive the cache (invalidateQueries) from the test */
  client?: QueryClient;
} = {}) {
  if (detailError) vi.mocked(api.gameDetail).mockRejectedValue(detailError);
  else vi.mocked(api.gameDetail).mockResolvedValue(detail as never);
  if (achsError) vi.mocked(api.gameAchievements).mockRejectedValue(achsError);
  else vi.mocked(api.gameAchievements).mockResolvedValue(achs as never);
  const QueryWrapper = createQueryWrapper(client);
  return render(
    <QueryWrapper>
      <MemoryRouter initialEntries={["/games/7"]}>
        <Routes>
          <Route path="/games/:id" element={<GameDetailPage />} />
        </Routes>
      </MemoryRouter>
    </QueryWrapper>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mockAuth.isAdmin = false;
});

describe("game detail error states", () => {
  it("shows the server's message when loading the game fails", async () => {
    setup({ detailError: new ApiError(404, "Game not found in this library") });

    expect(await screen.findByText("Game not found in this library")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /back/i })).toBeInTheDocument();
  });

  it("shows the server's message when loading achievements fails", async () => {
    setup({ achsError: new ApiError(500, "Achievements unavailable") });

    expect(await screen.findByText("Achievements unavailable")).toBeInTheDocument();
    expect(await screen.findByText("Playtime")).toBeInTheDocument();
  });

  it("keeps cached achievements on screen when their background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    setup({ client });
    expect(await screen.findByText("First Steps")).toBeInTheDocument();

    vi.mocked(api.gameAchievements).mockRejectedValueOnce(new ApiError(500, "achievements down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["game", 7, "achievements"] });
    });

    expect(screen.getByText("First Steps")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("achievements down")).not.toBeInTheDocument();
  });

  it("warns above the game when its background refetch fails, keeping the detail", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    setup({ client });
    expect(await screen.findByText("Some Game")).toBeInTheDocument();

    vi.mocked(api.gameDetail).mockRejectedValueOnce(new ApiError(500, "detail down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["game", 7], exact: true });
    });

    expect(screen.getByText("Some Game")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("detail down")).not.toBeInTheDocument();
  });
});

describe("game detail stat hero", () => {
  it("shows playtime, completion and time-to-beat as hero tiles", async () => {
    setup();

    expect(await screen.findByText("Playtime")).toBeInTheDocument();
    // The sidebar's StatBox trio is gone: one Completion tile, not two boxes.
    expect(screen.getAllByText("Completion")).toHaveLength(1);
    expect(screen.getByText("17/42")).toBeInTheDocument();
    // "12h 30m" lives only in the hero tile — the header meta row is gone.
    expect(screen.getAllByText("12h 30m")).toHaveLength(1);
    // The multi-part time-to-beat box is still in the sidebar next to the tile.
    expect(screen.getAllByText("Time to beat")).toHaveLength(2);
  });

  it("carries points and last-played into the hero instead of the header meta row", async () => {
    setup();

    expect(await screen.findByText("Playtime")).toBeInTheDocument();
    expect(screen.getByText(/^points$/i)).toBeInTheDocument();
    expect(screen.getByText("1,234")).toBeInTheDocument();
    expect(screen.getByText(/^last played$/i)).toBeInTheDocument();
    // the old header meta row no longer renders the raw "earned / total"
    expect(screen.queryByText("17 / 42")).not.toBeInTheDocument();
  });

  it("renders Store and Change Art as ghost buttons in the header", async () => {
    setup();

    await screen.findByText("Playtime");
    expect(screen.getByRole("link", { name: /store/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /change art/i })).toBeInTheDocument();
  });

  it("draws the completion ring with a gradient stroke and the % in the centre", async () => {
    setup();

    expect(await screen.findByText("Playtime")).toBeInTheDocument();
    // the ring is an inline SVG arc with a gradient stroke, not a flat bar
    const gradient = document.querySelector("linearGradient");
    expect(gradient).not.toBeNull();
    expect(document.querySelector('circle[stroke^="url(#"]')).not.toBeNull();
    // the % appears once — in the ring; the duplicate bar under the hero is gone
    expect(screen.getAllByText("40%")).toHaveLength(1);
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("sits above the achievement list", async () => {
    setup();

    const hero = await screen.findByText("Playtime");
    const list = screen.getByPlaceholderText("Search achievements…");
    expect(hero.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("rarity breakdown bar", () => {
  it("stacks one segment per tier and keeps a legend underneath", async () => {
    setup();

    expect(await screen.findByText("Rarity breakdown")).toBeInTheDocument();
    const bar = screen.getByRole("img", { name: /Rarity breakdown/ });
    expect(bar).toHaveAttribute(
      "aria-label",
      "Rarity breakdown — Legendary: 1, Epic: 3, Rare: 8, Uncommon: 12, Common: 18",
    );
    // Legendary is 2% of 42 — too narrow for an in-segment count, so only the
    // legend carries it. Common is 43% wide and prints its count in the bar.
    expect(within(bar).queryByText("1")).toBeNull();
    expect(within(bar).getByText("18")).toBeInTheDocument();
    // the legend keeps every tier readable regardless of its width
    expect(screen.getByText("Legendary")).toBeInTheDocument();
    expect(screen.getByText("Epic")).toBeInTheDocument();
    expect(screen.getByText("Common")).toBeInTheDocument();
  });
});

describe("guide links", () => {
  it("shows a labeled Guide chip on locked achievements only", async () => {
    setup();

    const chip = await screen.findByRole("link", { name: "Open the guide for Still Locked" });
    expect(chip).toHaveTextContent("Guide");
    // no cached link, steam game -> the client-side slug guess of the game page
    expect(chip).toHaveAttribute("href", "https://truesteamachievements.com/game/Some-Game/achievements");
    expect(screen.queryByRole("link", { name: /First Steps/ })).toBeNull();
  });

  it("prefers a server-confirmed per-achievement guide_url when present", async () => {
    setup({
      achs: achievements.map((a) =>
        a.platform_ach_id === "a2"
          ? { ...a, guide_url: "https://truesteamachievements.com/a9/still-locked-achievement" }
          : a,
      ),
    });

    const chip = await screen.findByRole("link", { name: "Open the guide for Still Locked" });
    expect(chip).toHaveAttribute("href", "https://truesteamachievements.com/a9/still-locked-achievement");
  });

  it("links the header Guides entry to the game's guide page", async () => {
    setup({ detail: game({ guide_url: "https://truesteamachievements.com/game/Some-Game/achievements" }) });

    const guides = await screen.findByRole("link", { name: /Guides/ });
    expect(guides).toHaveAttribute("href", "https://truesteamachievements.com/game/Some-Game/achievements");
  });
});

describe("Exophase catalog import", () => {
  beforeEach(() => {
    mockAuth.isAdmin = true;
    vi.spyOn(window, "alert").mockImplementation(() => {});
    vi.spyOn(window, "prompt").mockReturnValue(null);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("prompts for an alt title on a 404 no-match and reports the retry result", async () => {
    setup({ detail: game({ platform: "xbox" }) });
    await screen.findByText("Playtime");
    vi.mocked(api.importExophaseCatalog)
      .mockRejectedValueOnce(new ApiError(404, "No Exophase awards found for 'Some Game' (tried: some-game-xbox-360)."))
      .mockResolvedValueOnce({ game_name: "Some Game", exo_slug: "some-game-xbox-360", awards_found: 5, achievements_created: 2 });
    vi.mocked(window.prompt).mockReturnValue("Some Game Alt");

    fireEvent.click(screen.getByRole("button", { name: /import full catalog/i }));

    await waitFor(() => expect(window.alert).toHaveBeenCalledWith('Imported 2 achievement(s) from "Some Game".'));
    expect(window.prompt).toHaveBeenCalledWith(expect.stringContaining("No Exophase awards found"));
    expect(api.importExophaseCatalog).toHaveBeenLastCalledWith(7, "Some Game Alt");
  });

  it("alerts other failures directly without prompting for an alt title", async () => {
    setup({ detail: game({ platform: "xbox" }) });
    await screen.findByText("Playtime");
    vi.mocked(api.importExophaseCatalog).mockRejectedValueOnce(new ApiError(500, "boom"));

    fireEvent.click(screen.getByRole("button", { name: /import full catalog/i }));

    await waitFor(() => expect(window.alert).toHaveBeenCalledWith("boom"));
    expect(window.prompt).not.toHaveBeenCalled();
  });
});
