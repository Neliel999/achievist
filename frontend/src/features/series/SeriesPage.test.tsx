import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SeriesSummary } from "../../types";

vi.mock("../../api", () => ({
  api: {
    seriesList: vi.fn(),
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
const { SeriesPage } = await import("./SeriesPage");

const persona: SeriesSummary = {
  id: 1,
  name: "Persona",
  slug: "persona",
  description: "JRPG saga",
  icon_url: null,
  hero_url: null,
  game_count: 5,
  completed_count: 2,
  total_earned: 120,
  total_possible: 400,
  completion_pct: 30,
};

function renderPage() {
  return render(
    <MemoryRouter>
      <SeriesPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  authState.isAdmin = true;
});

describe("SeriesPage", () => {
  it("renders series cards with aggregate stats", async () => {
    vi.mocked(api.seriesList).mockResolvedValue([persona]);
    renderPage();

    expect(await screen.findByText("Persona")).toBeTruthy();
    expect(screen.getByText("30%")).toBeTruthy();
    expect(screen.getByText("2/5 games")).toBeTruthy();
    expect(screen.getByText("120/400")).toBeTruthy();
    expect(screen.getByText("JRPG saga")).toBeTruthy();
  });

  it("shows the create button to admins only", async () => {
    vi.mocked(api.seriesList).mockResolvedValue([]);
    authState.isAdmin = true;
    const { unmount } = renderPage();
    expect(await screen.findByRole("button", { name: /new series/i })).toBeTruthy();
    unmount();

    authState.isAdmin = false;
    renderPage();
    await screen.findByText(/no series yet/i);
    expect(screen.queryByRole("button", { name: /new series/i })).toBeNull();
  });

  it("shows an empty state when there are no series", async () => {
    vi.mocked(api.seriesList).mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText(/no series yet/i)).toBeTruthy();
  });

  it("shows the error when the list fails to load", async () => {
    vi.mocked(api.seriesList).mockRejectedValue(new Error("500 boom"));
    renderPage();
    expect(await screen.findByText(/500 boom/)).toBeTruthy();
  });

  it("renders the SteamGridDB hero full-bleed on the card when hero_url is set", async () => {
    vi.mocked(api.seriesList).mockResolvedValue([
      { ...persona, hero_url: "https://img/sgdb/persona-hero.jpg" },
    ]);
    const { container } = renderPage();
    await screen.findByText("Persona");
    const hero = container.querySelector("img[src='https://img/sgdb/persona-hero.jpg']");
    expect(hero).toBeTruthy();
    // full-bleed: covers the whole card, not a small thumbnail
    expect(hero!.className).toContain("inset-0");
    expect(hero!.className).toContain("object-cover");
  });

  it("falls back to the icon as card art when there is no hero", async () => {
    vi.mocked(api.seriesList).mockResolvedValue([
      { ...persona, icon_url: "https://img/icon.png", hero_url: null },
    ]);
    const { container } = renderPage();
    await screen.findByText("Persona");
    expect(container.querySelector("img[src='https://img/icon.png']")).toBeTruthy();
  });
});
