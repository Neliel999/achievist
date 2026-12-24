import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { GroupingSuggestion } from "../../types";
import { ToastProvider } from "../../lib/toast";

vi.mock("../../api", () => ({
  api: {
    groupGames: vi.fn(),
    dismissGroupingSuggestion: vi.fn(),
  },
}));

// imported after the mock so the modal picks up the stub
const { api } = await import("../../api");
const { GroupingSuggestionsModal } = await import("./GroupingSuggestionsModal.tsx");

const suggestion: GroupingSuggestion = {
  games: [
    { platform_game_id: 2, platform: "gog", psn_console: null, name: "Hades Deluxe Edition", completion_pct: 80, aliases: [], canonical_game_id: null, igdb_id: null, igdb_name: null },
    { platform_game_id: 1, platform: "steam", psn_console: null, name: "Hades", completion_pct: 50, aliases: [], canonical_game_id: null, igdb_id: null, igdb_name: null },
  ],
};

function setup(suggestions = [suggestion]) {
  vi.mocked(api.groupGames).mockResolvedValue({ canonical_game_id: 9 });
  vi.mocked(api.dismissGroupingSuggestion).mockResolvedValue({ dismissed: 1 });
  const handlers = { onClose: vi.fn(), onGrouped: vi.fn(), onDismissed: vi.fn() };
  render(
    <ToastProvider>
      <GroupingSuggestionsModal suggestions={suggestions} {...handlers} />
    </ToastProvider>,
  );
  return handlers;
}

beforeEach(() => vi.clearAllMocks());

describe("GroupingSuggestionsModal", () => {
  it("groups a suggestion on request and closes", async () => {
    const handlers = setup();
    // the cluster's title and its entry chip both carry the name
    expect(screen.getAllByText("Hades Deluxe Edition")).toHaveLength(2);
    expect(screen.getByText("Hades")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Group" }));
    await waitFor(() => expect(api.groupGames).toHaveBeenCalledWith([2, 1]));
    expect(handlers.onGrouped).toHaveBeenCalledTimes(1);
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Grouped 2 games")).toBeInTheDocument();
  });

  it("dismisses a suggestion without grouping it", async () => {
    const handlers = setup();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(api.dismissGroupingSuggestion).toHaveBeenCalledWith([2, 1]));
    expect(api.groupGames).not.toHaveBeenCalled();
    expect(handlers.onDismissed).toHaveBeenCalledTimes(1);
    expect(handlers.onClose).not.toHaveBeenCalled();
  });

  it("says so when there is nothing to suggest", () => {
    setup([]);
    expect(screen.getByText("No grouping suggestions.")).toBeInTheDocument();
  });
});
