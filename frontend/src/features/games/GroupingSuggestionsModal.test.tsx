import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { GroupingSuggestion } from "../../types";
import { ToastProvider } from "../../lib/toast";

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
    groupingSuggestions: vi.fn(),
    groupGames: vi.fn(),
    dismissGroupingSuggestion: vi.fn(),
  },
}));

// imported after the mock so the modal picks up the stub
const { api, ApiError } = await import("../../api");
const { appQueryDefaults, createQueryWrapper } = await import("../../lib/queryClient");
const { GroupingSuggestionsModal } = await import("./GroupingSuggestionsModal.tsx");

const suggestion: GroupingSuggestion = {
  games: [
    { platform_game_id: 2, platform: "gog", psn_console: null, name: "Hades Deluxe Edition", completion_pct: 80, aliases: [], canonical_game_id: null, igdb_id: null, igdb_name: null },
    { platform_game_id: 1, platform: "steam", psn_console: null, name: "Hades", completion_pct: 50, aliases: [], canonical_game_id: null, igdb_id: null, igdb_name: null },
  ],
};

function setup(
  suggestions = [suggestion],
  error?: Error,
  { request, client }: {
    request?: Promise<{ suggestions: GroupingSuggestion[] }>;
    client?: QueryClient;
  } = {},
) {
  if (request) vi.mocked(api.groupingSuggestions).mockReturnValue(request);
  else if (error) vi.mocked(api.groupingSuggestions).mockRejectedValue(error);
  else vi.mocked(api.groupingSuggestions).mockResolvedValue({ suggestions });
  vi.mocked(api.groupGames).mockResolvedValue({ canonical_game_id: 9 });
  vi.mocked(api.dismissGroupingSuggestion).mockResolvedValue({ dismissed: 1 });
  const handlers = { onClose: vi.fn() };
  const QueryWrapper = createQueryWrapper(client);
  render(
    <QueryWrapper>
      <ToastProvider>
        <GroupingSuggestionsModal {...handlers} />
      </ToastProvider>
    </QueryWrapper>,
  );
  return handlers;
}

beforeEach(() => vi.clearAllMocks());

describe("GroupingSuggestionsModal", () => {
  it("groups a suggestion on request and closes", async () => {
    const handlers = setup();
    // the cluster's title and its entry chip both carry the name
    expect(await screen.findAllByText("Hades Deluxe Edition")).toHaveLength(2);
    expect(screen.getByText("Hades")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Group" }));
    await waitFor(() => expect(api.groupGames).toHaveBeenCalledWith([2, 1]));
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Grouped 2 games")).toBeInTheDocument();
  });

  it("dismisses a suggestion without grouping it", async () => {
    const handlers = setup();
    await screen.findAllByText("Hades Deluxe Edition");

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(api.dismissGroupingSuggestion).toHaveBeenCalledWith([2, 1]));
    expect(api.groupGames).not.toHaveBeenCalled();
    expect(handlers.onClose).not.toHaveBeenCalled();
  });

  it("says so when there is nothing to suggest", async () => {
    setup([]);
    expect(await screen.findByText("No grouping suggestions.")).toBeInTheDocument();
  });

  it("shows the server's error message when loading suggestions fails", async () => {
    setup([], new ApiError(500, "Suggestions unavailable"));
    expect(await screen.findByText("Suggestions unavailable")).toBeInTheDocument();
  });

  it("announces loading suggestions with a status role", async () => {
    let resolve!: (v: { suggestions: GroupingSuggestion[] }) => void;
    const request = new Promise<{ suggestions: GroupingSuggestion[] }>((res) => {
      resolve = res;
    });
    setup([], undefined, { request });
    expect(screen.getByRole("status")).toHaveTextContent("Loading suggestions…");

    await act(async () => {
      resolve({ suggestions: [] });
    });
    expect(await screen.findByText("No grouping suggestions.")).toBeInTheDocument();
  });

  it("keeps the cached suggestions on screen when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    setup([suggestion], undefined, { client });
    expect(await screen.findAllByText("Hades Deluxe Edition")).toHaveLength(2);

    vi.mocked(api.groupingSuggestions).mockRejectedValueOnce(new ApiError(500, "suggestions down"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["grouping-suggestions"] });
    });

    expect(screen.getAllByText("Hades Deluxe Edition")).toHaveLength(2);
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("suggestions down")).not.toBeInTheDocument();
  });
});
