import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GuideLink } from "./GuideLink";
import { gameDirectUrl, guideSearchUrl } from "../lib/guideLink";

describe("GuideLink", () => {
  it("prefers the server-confirmed per-achievement permalink and shows the direct variant", () => {
    const { container } = render(
      <GuideLink
        platform="steam"
        gameName="Hades"
        achievementName="Escape Attempt"
        achievementGuideUrl="https://truesteamachievements.com/a1/escape-attempt-achievement"
        gameGuideUrl="https://truesteamachievements.com/game/Hades/achievements"
      />,
    );
    const link = screen.getByRole("link", { name: "Open the guide for Escape Attempt" });
    expect(link).toHaveAttribute("href", "https://truesteamachievements.com/a1/escape-attempt-achievement");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(link).toHaveAttribute("title", "Open the guide for this achievement");
    expect(container.querySelector("svg.lucide-book-open")).not.toBeNull();
    expect(container.querySelector("svg.lucide-search")).toBeNull();
  });

  it("falls back to the cached game-level link when the achievement has none", () => {
    render(
      <GuideLink
        platform="xbox"
        gameName="Hades"
        achievementName="X"
        gameGuideUrl="https://www.trueachievements.com/game/Hades/achievements"
      />,
    );
    expect(screen.getByRole("link")).toHaveAttribute(
      "href",
      "https://www.trueachievements.com/game/Hades/achievements",
    );
  });

  it("falls back to the client-side slug guess for steam/xbox games", () => {
    render(<GuideLink platform="steam" gameName="Borderlands GOTY" achievementName="Y" />);
    expect(screen.getByRole("link")).toHaveAttribute("href", gameDirectUrl("steam", "Borderlands GOTY"));
  });

  it("falls back to a Google site: search for platforms without a name-keyed guide site", () => {
    const { container } = render(<GuideLink platform="psn" gameName="Some Game" achievementName="Zed" />);
    const link = screen.getByRole("link", { name: "Search for a guide for Zed" });
    expect(link).toHaveAttribute("href", guideSearchUrl("psn", "Some Game", "Zed"));
    expect(link).toHaveAttribute(
      "title",
      "No direct guide page — opens a Google search for this achievement",
    );
    expect(container.querySelector("svg.lucide-search")).not.toBeNull();
    expect(container.querySelector("svg.lucide-book-open")).toBeNull();
  });

  it("passes extra anchor props through (e.g. stopPropagation on clickable rows)", () => {
    const onClick = vi.fn();
    render(<GuideLink platform="steam" gameName="G" achievementName="A" onClick={onClick} />);
    fireEvent.click(screen.getByRole("link"));
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
