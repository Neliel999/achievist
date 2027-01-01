import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { GameDetail } from "../../types";
import { GameDetailHeader } from "./GameDetailHeader";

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
  playtime_minutes: null,
  earned_achievements: 0,
  total_achievements: 0,
  completion_pct: 0,
  last_played_at: null,
  hltb_main: null,
  hltb_extra: null,
  hltb_complete: null,
  rarity_summary: [],
  total_points: 0,
  portrait_cover_url: null,
  ...over,
});

function setup({
  detail = game(),
  art = null,
  storeUrl = null,
  storeUrlIsSearch = false,
  onChangeArt = vi.fn(),
}: {
  detail?: GameDetail;
  art?: string | null;
  storeUrl?: string | null;
  storeUrlIsSearch?: boolean;
  onChangeArt?: () => void;
} = {}) {
  render(
    <GameDetailHeader
      game={detail}
      art={art}
      storeUrl={storeUrl}
      storeUrlIsSearch={storeUrlIsSearch}
      onChangeArt={onChangeArt}
    />,
  );
  return { onChangeArt };
}

describe("GameDetailHeader", () => {
  it("renders the game name, platform badge and art thumbnail when art is available", () => {
    setup({
      detail: game({ name: "Hades", platform: "steam" }),
      art: "/api/img?url=cover",
    });

    expect(screen.getByRole("heading", { name: "Hades" })).toBeInTheDocument();
    expect(screen.getByText("Steam")).toBeInTheDocument();
    const img = document.querySelector("img");
    expect(img).not.toBeNull();
    expect(img).toHaveAttribute("src", "/api/img?url=cover");
    expect(img).toHaveAttribute("alt", "");
  });

  it("omits the art thumbnail when the view model has no art", () => {
    setup({ art: null });

    expect(document.querySelector("img")).toBeNull();
  });

  it("renders the store link and labels search fallbacks", () => {
    setup({
      storeUrl: "https://store.steampowered.com/app/app-7",
      storeUrlIsSearch: false,
    });
    const store = screen.getByRole("link", { name: /store/i });
    expect(store).toHaveAttribute("href", "https://store.steampowered.com/app/app-7");
    expect(store).toHaveAttribute("target", "_blank");
    expect(store).toHaveAttribute("rel", "noopener");
    expect(store).not.toHaveAttribute("title");
  });

  it("marks a search store fallback and omits the link when there is no store URL", () => {
    const { unmount } = render(
      <GameDetailHeader
        game={game({ platform: "xbox" })}
        art={null}
        storeUrl="https://www.xbox.com/search?q=Some%20Game"
        storeUrlIsSearch
        onChangeArt={vi.fn()}
      />,
    );
    const store = screen.getByRole("link", { name: /search store/i });
    expect(store).toHaveAttribute("title", "Search the store for this game — not a guaranteed exact match");
    unmount();

    setup({ storeUrl: null });
    expect(screen.queryByRole("link", { name: /store/i })).toBeNull();
  });

  it("prefers a server-confirmed guide URL and falls back to the platform slug guess", () => {
    const { unmount } = render(
      <GameDetailHeader
        game={game({ guide_url: "https://example.com/confirmed-guide" })}
        art={null}
        storeUrl={null}
        storeUrlIsSearch={false}
        onChangeArt={vi.fn()}
      />,
    );
    expect(screen.getByRole("link", { name: /guides/i })).toHaveAttribute(
      "href",
      "https://example.com/confirmed-guide",
    );
    unmount();

    setup({ detail: game({ guide_url: null }), storeUrl: null });
    expect(screen.getByRole("link", { name: /guides/i })).toHaveAttribute(
      "href",
      "https://truesteamachievements.com/game/Some-Game/achievements",
    );
  });

  it("calls onChangeArt when the Change Art button is clicked", () => {
    const onChangeArt = vi.fn();
    setup({ onChangeArt });

    fireEvent.click(screen.getByRole("button", { name: /change art/i }));
    expect(onChangeArt).toHaveBeenCalledTimes(1);
  });
});
