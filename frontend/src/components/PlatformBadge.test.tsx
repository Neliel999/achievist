import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// The icon manifest is cached at module level (fetched once per page load),
// so each test re-imports the component fresh: resetModules + doMock gives
// every test its own platformIcons mock and its own cache.
const platformIcons = vi.fn();

beforeEach(() => {
  vi.resetModules();
  platformIcons.mockReset();
  vi.doMock("../api", () => ({ api: { platformIcons } }));
});

async function setup(manifest: () => Promise<unknown>) {
  platformIcons.mockImplementation(manifest);
  const { PlatformBadge } = await import("./PlatformBadge");
  return PlatformBadge;
}

const ok = (icons: Record<string, string>) => async () => ({ etag: '"e"', icons });

describe("PlatformBadge", () => {
  it("renders an icon-only badge when the manifest has an icon for the platform", async () => {
    const PlatformBadge = await setup(ok({ steam: "/api/platform-icons/steam.svg" }));
    const { container } = render(<PlatformBadge platform="steam" />);
    await waitFor(() => {
      expect(container.querySelector("img")?.getAttribute("src")).toBe("/api/platform-icons/steam.svg");
    });
    // icon-only: the label is kept for screen readers/tooltip, not as visible text
    const img = container.querySelector("img");
    expect(img?.getAttribute("alt")).toBe("Steam");
    expect(container.querySelector("span")?.getAttribute("title")).toBe("Steam");
    expect(screen.queryByText("Steam")).toBeNull();
    // the stock dot is replaced, not duplicated
    expect(container.querySelector("span.rounded-full")).toBeNull();
  });

  it("falls back to the dot + label badge when the platform has no icon", async () => {
    const PlatformBadge = await setup(ok({ xbox: "/api/platform-icons/xbox.png" }));
    const { container } = render(<PlatformBadge platform="steam" />);
    await waitFor(() => expect(platformIcons).toHaveBeenCalledTimes(1));
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("span.rounded-full")).not.toBeNull();
    expect(screen.getByText("Steam")).toBeInTheDocument();
  });

  it("falls back to the stock badge when the manifest request fails", async () => {
    const PlatformBadge = await setup(async () => {
      throw new Error("500");
    });
    const { container } = render(<PlatformBadge platform="psn" />);
    await waitFor(() => expect(platformIcons).toHaveBeenCalledTimes(1));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("PlayStation")).toBeInTheDocument();
  });

  it("fetches the manifest once no matter how many badges render", async () => {
    const PlatformBadge = await setup(ok({ steam: "/api/platform-icons/steam.svg" }));
    const { container } = render(
      <>
        <PlatformBadge platform="steam" />
        <PlatformBadge platform="xbox" />
        <PlatformBadge platform="psn" />
      </>,
    );
    await waitFor(() => {
      expect(container.querySelectorAll("img").length).toBe(1);
    });
    expect(platformIcons).toHaveBeenCalledTimes(1);
  });

  it("keeps text console chips when no console-scoped overrides exist", async () => {
    const PlatformBadge = await setup(ok({ psn: "/api/platform-icons/psn.svg" }));
    const { container } = render(<PlatformBadge platform="psn" console="PS5,PS4" />);
    await waitFor(() => expect(platformIcons).toHaveBeenCalledTimes(1));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("PS5")).toBeInTheDocument();
    expect(screen.getByText("PS4")).toBeInTheDocument();
  });

  it("renders console chips as icons when console-scoped overrides exist, dropping consoles without one (PC)", async () => {
    const PlatformBadge = await setup(
      ok({ psn: "/api/platform-icons/psn.svg", "psn-PS5": "/api/platform-icons/psn-PS5.svg" }),
    );
    const { container } = render(<PlatformBadge platform="psn" console="PS5,PSPC" />);
    await waitFor(() => expect(container.querySelector("img")).toBeTruthy());
    const imgs = container.querySelectorAll("img");
    expect(imgs.length).toBe(1);
    expect(imgs[0].getAttribute("src")).toBe("/api/platform-icons/psn-PS5.svg");
    expect(imgs[0].getAttribute("alt")).toBe("PS5");
    // PC has no psn-PSPC icon: its chip is dropped in display only
    expect(screen.queryByText("PC")).toBeNull();
    // icon-only chip: no visible text either
    expect(screen.queryByText("PS5")).toBeNull();
  });

  it("falls back to the platform badge when no console chip has an icon (PC-only game)", async () => {
    const PlatformBadge = await setup(
      ok({ psn: "/api/platform-icons/psn.svg", "psn-PS5": "/api/platform-icons/psn-PS5.svg" }),
    );
    const { container } = render(<PlatformBadge platform="psn" console="PSPC" />);
    await waitFor(() => expect(container.querySelector("img")).toBeTruthy());
    expect(container.querySelector("img")?.getAttribute("alt")).toBe("PlayStation");
    expect(screen.queryByText("PC")).toBeNull();
  });
});
