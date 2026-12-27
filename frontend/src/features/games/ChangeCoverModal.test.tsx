import { act, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SgdbSearchResponse, SgdbSearchResult } from "../../types";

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
    sgdbSearch: vi.fn(),
    artSet: vi.fn(),
  },
}));

// imported after the mock so the modal picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { ChangeCoverModal } = await import("./ChangeCoverModal.tsx");

const mocked = vi.mocked(api);

function game(id: number, name: string): SgdbSearchResult {
  return { id, name, heroes: [], grids: [], verticals: [], icons: [] };
}

/** A promise the test resolves by hand, to control response ordering. */
function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function setup(initialQuery = "", client?: QueryClient) {
  const handlers = { onClose: vi.fn(), onChanged: vi.fn() };
  const QueryWrapper = createQueryWrapper(client);
  const utils = render(
    <QueryWrapper>
      <ChangeCoverModal gameId={1} initialQuery={initialQuery} {...handlers} />
    </QueryWrapper>,
  );
  return { ...utils, ...handlers };
}

// Fake timers drive the 350ms debounce. No waitFor/find*: under Vitest RTL
// only advances Jest's fake timers, so every step is an explicit act() around
// advanceTimersByTimeAsync, which also flushes queued microtasks. The extra
// 0ms advance flushes react-query's notification timer scheduled when a
// request started during the debounce tick settles.
async function tick(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

function searchInput() {
  return screen.getByPlaceholderText(/Search SteamGridDB/);
}

beforeEach(() => {
  vi.useFakeTimers();
  mocked.sgdbSearch.mockResolvedValue({ games: [] });
  mocked.artSet.mockResolvedValue({ status: "ok" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("ChangeCoverModal search", () => {
  it("searches the initial query on mount", async () => {
    mocked.sgdbSearch.mockResolvedValue({ games: [game(1, "Hades")] });
    setup("Hades");
    await tick();
    expect(mocked.sgdbSearch).toHaveBeenCalledTimes(1);
    expect(mocked.sgdbSearch).toHaveBeenCalledWith("Hades");
    expect(screen.getByText("Hades")).toBeInTheDocument();
  });

  it("debounces rapid typing into a single request", async () => {
    setup();
    fireEvent.change(searchInput(), { target: { value: "h" } });
    await tick(100);
    fireEvent.change(searchInput(), { target: { value: "ha" } });
    await tick(100);
    fireEvent.change(searchInput(), { target: { value: "hades" } });
    await tick(350);
    expect(mocked.sgdbSearch).toHaveBeenCalledTimes(1);
    expect(mocked.sgdbSearch).toHaveBeenCalledWith("hades");
  });

  it("shows the newer results when an older search resolves last", async () => {
    const stale = deferred<SgdbSearchResponse>();
    mocked.sgdbSearch
      .mockImplementationOnce(() => stale.promise)
      .mockResolvedValueOnce({ games: [game(2, "Newer Game")] });
    setup();

    fireEvent.change(searchInput(), { target: { value: "old" } });
    await tick(350);
    expect(mocked.sgdbSearch).toHaveBeenCalledWith("old");

    fireEvent.change(searchInput(), { target: { value: "new" } });
    await tick(350);
    expect(screen.getByText("Newer Game")).toBeInTheDocument();

    // The first (slower) response lands after the second: it must not
    // overwrite what is on screen.
    stale.resolve({ games: [game(1, "Stale Game")] });
    await tick();
    expect(screen.getByText("Newer Game")).toBeInTheDocument();
    expect(screen.queryByText("Stale Game")).not.toBeInTheDocument();
  });

  it("fires no request when unmounted mid-debounce", async () => {
    const { unmount } = setup();
    fireEvent.change(searchInput(), { target: { value: "zelda" } });
    unmount();
    await tick(1000);
    expect(mocked.sgdbSearch).not.toHaveBeenCalled();
  });

  it("closes on Escape (handled by useModal)", () => {
    const { onClose } = setup();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("shows the thrown error message when the search request fails", async () => {
    // The API throws on non-2xx (e.g. 500 "SGDB not configured") instead of
    // resolving with an {error} body; the query's error state renders it.
    mocked.sgdbSearch.mockRejectedValue(new Error("SGDB not configured"));
    setup();
    fireEvent.change(searchInput(), { target: { value: "hades" } });
    await tick(350);
    expect(screen.getByRole("alert")).toHaveTextContent("SGDB not configured");
  });

  it("keeps the cached results and warns when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    mocked.sgdbSearch.mockResolvedValueOnce({ games: [game(1, "Hades")] });
    setup("Hades", client);
    await tick();
    expect(screen.getByText("Hades")).toBeInTheDocument();

    mocked.sgdbSearch.mockRejectedValueOnce(new ApiError(500, "sgdb down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["sgdb-search", "Hades"] });
    });
    await tick();
    expect(screen.getByText("Hades")).toBeInTheDocument();
    expect(screen.getByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("sgdb down")).not.toBeInTheDocument();
  });
});
