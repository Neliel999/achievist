import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { useGamesFilters } from "./useGamesFilters";

function renderFilters(initialEntry = "/games") {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[initialEntry]}>{children}</MemoryRouter>
  );
  return renderHook(
    () => {
      const filters = useGamesFilters();
      const location = useLocation();
      return { filters, search: location.search };
    },
    { wrapper },
  );
}

describe("useGamesFilters", () => {
  it("defaults absent params and treats an invalid view as grid", () => {
    const { result } = renderFilters("/games?view=bogus");

    expect(result.current.filters.sort).toBe("recent");
    expect(result.current.filters.platform).toBe("");
    expect(result.current.filters.console).toBe("");
    expect(result.current.filters.completion).toBe("");
    expect(result.current.filters.search).toBe("");
    expect(result.current.filters.view).toBe("grid");
    expect(result.current.filters.expandedDeck).toBeNull();
    expect(result.current.filters.filterParams).toEqual({
      sort: "recent",
      platform: undefined,
      console: undefined,
      completion: undefined,
      search: undefined,
    });
  });

  it("parses raw URL params and builds the fetch params", () => {
    const { result } = renderFilters(
      "/games?sort=name&platform=psn&console=PS5&completion=completed&search=zeus&view=list&deck=12",
    );

    expect(result.current.filters.sort).toBe("name");
    expect(result.current.filters.platform).toBe("psn");
    expect(result.current.filters.console).toBe("PS5");
    expect(result.current.filters.completion).toBe("completed");
    expect(result.current.filters.search).toBe("zeus");
    expect(result.current.filters.view).toBe("list");
    expect(result.current.filters.expandedDeck).toBe(12);
    expect(result.current.filters.filterParams).toEqual({
      sort: "name",
      platform: "psn",
      console: "PS5",
      completion: "completed",
      search: "zeus",
    });
  });

  it("passes the console filter through only when platform is psn", () => {
    const { result } = renderFilters("/games?platform=steam&console=PS5");
    expect(result.current.filters.console).toBe("PS5");
    expect(result.current.filters.filterParams.console).toBeUndefined();
  });

  it("sets truthy params and deletes empty ones from the URL", () => {
    const { result } = renderFilters();

    act(() => result.current.filters.updateParam("sort", "playtime"));
    expect(result.current.search).toBe("?sort=playtime");

    act(() => result.current.filters.updateParam("view", "list"));
    expect(result.current.search).toContain("view=list");
    expect(result.current.filters.view).toBe("list");

    act(() => result.current.filters.updateParam("sort", ""));
    expect(result.current.search).toBe("?view=list");
  });

  it("applies multiple param writes atomically so one is not lost", () => {
    const { result } = renderFilters("/games?platform=psn&console=PS5");

    act(() => result.current.filters.setParams({ platform: "steam", console: "" }));
    expect(result.current.search).toBe("?platform=steam");
  });

  it("debounces the search value fed into the fetch params", () => {
    vi.useFakeTimers();
    try {
      const { result } = renderFilters();

      act(() => result.current.filters.updateParam("search", "hades"));
      expect(result.current.filters.search).toBe("hades");
      expect(result.current.filters.filterParams.search).toBeUndefined();

      act(() => {
        vi.advanceTimersByTime(299);
      });
      expect(result.current.filters.filterParams.search).toBeUndefined();

      act(() => {
        vi.advanceTimersByTime(1);
      });
      expect(result.current.filters.filterParams.search).toBe("hades");
    } finally {
      vi.useRealTimers();
    }
  });
});
