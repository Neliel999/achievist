import { act, renderHook } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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
    refreshGuideLinks: vi.fn(),
    importExophaseCatalog: vi.fn(),
  },
}));

// imported after the mock so the hook picks up the stubs
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { useGameDetailActions } = await import("./useGameDetailActions");

function setup({
  entries = ["/games/7"],
  initialIndex,
  client = new QueryClient({ defaultOptions: appQueryDefaults }),
}: {
  entries?: string[];
  initialIndex?: number;
  client?: QueryClient;
} = {}) {
  const QueryWrapper = createQueryWrapper(client);
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryWrapper>
      <MemoryRouter initialEntries={entries} initialIndex={initialIndex}>
        {children}
      </MemoryRouter>
    </QueryWrapper>
  );
  const render = () =>
    renderHook(() => ({ actions: useGameDetailActions(7), location: useLocation() }), { wrapper });
  return { client, render };
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useGameDetailActions", () => {
  it("falls back to the library when the entry has no in-app history", () => {
    const { render } = setup({ entries: ["/games/7"] });
    const { result } = render();

    expect(result.current.location.pathname).toBe("/games/7");
    act(() => result.current.actions.goBack());
    expect(result.current.location.pathname).toBe("/");
  });

  it("navigates back when an in-app history exists", () => {
    const { render } = setup({ entries: ["/games", "/games/7"], initialIndex: 1 });
    const { result } = render();

    act(() => result.current.actions.goBack());
    expect(result.current.location.pathname).toBe("/games");
  });

  it("swallows guide-link refresh failures silently", async () => {
    vi.mocked(api.refreshGuideLinks).mockRejectedValueOnce(new Error("boom"));
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const { render } = setup();
    const { result } = render();

    await act(async () => {
      await result.current.actions.refreshGuideLinks();
    });

    expect(api.refreshGuideLinks).toHaveBeenCalledWith(7);
    expect(alert).not.toHaveBeenCalled();
  });

  it("invalidates the game cache after a successful guide-link refresh", async () => {
    vi.mocked(api.refreshGuideLinks).mockResolvedValueOnce({} as never);
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const { render } = setup({ client });
    const { result } = render();

    await act(async () => {
      await result.current.actions.refreshGuideLinks();
    });

    expect(api.refreshGuideLinks).toHaveBeenCalledWith(7);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["game", 7] });
  });

  it("prompts for an alt title on a 404 and reports the retry result", async () => {
    vi.mocked(api.importExophaseCatalog)
      .mockRejectedValueOnce(new ApiError(404, "No Exophase awards found for 'Some Game'."))
      .mockResolvedValueOnce({
        game_name: "Some Game",
        exo_slug: "some-game-xbox-360",
        awards_found: 5,
        achievements_created: 2,
      });
    const prompt = vi.spyOn(window, "prompt").mockReturnValue("Some Game Alt");
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const { render } = setup();
    const { result } = render();

    await act(async () => {
      await result.current.actions.importExophaseCatalog();
    });

    expect(prompt).toHaveBeenCalledWith(expect.stringContaining("No Exophase awards found"));
    expect(api.importExophaseCatalog).toHaveBeenLastCalledWith(7, "Some Game Alt");
    expect(alert).toHaveBeenCalledWith('Imported 2 achievement(s) from "Some Game".');
    expect(result.current.actions.importingCatalog).toBe(false);
  });

  it("alerts the failed retry after prompting for an alt title on a 404", async () => {
    vi.mocked(api.importExophaseCatalog)
      .mockRejectedValueOnce(new ApiError(404, "No Exophase awards found for 'Some Game'."))
      .mockRejectedValueOnce(new ApiError(500, "still nope"));
    const prompt = vi.spyOn(window, "prompt").mockReturnValue("Alt");
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const { render } = setup();
    const { result } = render();

    await act(async () => {
      await result.current.actions.importExophaseCatalog();
    });

    expect(prompt).toHaveBeenCalledWith(expect.stringContaining("No Exophase awards found"));
    expect(api.importExophaseCatalog).toHaveBeenLastCalledWith(7, "Alt");
    expect(alert).toHaveBeenCalledWith("still nope");
  });

  it("gives up quietly when the alt-title prompt is cancelled", async () => {
    vi.mocked(api.importExophaseCatalog).mockRejectedValueOnce(new ApiError(404, "No match"));
    vi.spyOn(window, "prompt").mockReturnValue(null);
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const { render } = setup();
    const { result } = render();

    await act(async () => {
      await result.current.actions.importExophaseCatalog();
    });

    expect(api.importExophaseCatalog).toHaveBeenCalledTimes(1);
    expect(alert).not.toHaveBeenCalled();
  });

  it("alerts non-404 import failures without prompting", async () => {
    vi.mocked(api.importExophaseCatalog).mockRejectedValueOnce(new ApiError(500, "boom"));
    const prompt = vi.spyOn(window, "prompt").mockReturnValue(null);
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const { render } = setup();
    const { result } = render();

    await act(async () => {
      await result.current.actions.importExophaseCatalog();
    });

    expect(alert).toHaveBeenCalledWith("boom");
    expect(prompt).not.toHaveBeenCalled();
  });

  it("toggles the cover modal and invalidates the route-keyed game cache on change", () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const { render } = setup({ client });
    const { result } = render();

    expect(result.current.actions.changingCover).toBe(false);
    act(() => result.current.actions.openChangingCover());
    expect(result.current.actions.changingCover).toBe(true);

    act(() => result.current.actions.onCoverChanged());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["game", 7] });

    act(() => result.current.actions.closeChangingCover());
    expect(result.current.actions.changingCover).toBe(false);
  });
});
