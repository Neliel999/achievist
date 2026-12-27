import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("../api", () => ({ api: { updateProfile: vi.fn() } }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("../lib/toast", () => ({ useToast: () => toast }));

// imported after the mock so the modules under test pick up the stub
const { api } = await import("../api");
const { createQueryWrapper } = await import("../lib/queryClient");
const { ProfileEditModal } = await import("./ProfileEditModal");

const profile = {
  display_name: "Sam",
  avatar_url: null,
  background_url: null,
  share_stats: true,
};

function setup(onClose = vi.fn()) {
  render(<ProfileEditModal profile={profile} onClose={onClose} />, {
    wrapper: createQueryWrapper(),
  });
  return { onClose };
}

/**
 * Export used to live on the Maintenance tab. Hiding that tab from non-admins
 * would have taken away their only way to get their own data out, so this
 * asserts it now hangs off the profile, which every account can open.
 */
describe("ProfileEditModal", () => {
  it("offers a download of your own data", () => {
    setup();
    const link = screen.getByRole("link", { name: /export my data/i });
    expect(link.getAttribute("href")).toBe("/api/export");
    expect(link.hasAttribute("download")).toBe(true);
  });

  it("saves the edited profile through a mutation and closes", async () => {
    vi.mocked(api.updateProfile).mockResolvedValue({ ...profile, display_name: "New Name" });
    const { onClose } = setup();

    fireEvent.change(screen.getByLabelText("Display name"), { target: { value: "New Name" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.updateProfile).toHaveBeenCalledWith(expect.objectContaining({ display_name: "New Name" }));
    expect(toast.success).toHaveBeenCalledWith("Profile updated");
  });

  it("toasts the failure message and keeps the modal open when saving fails", async () => {
    vi.mocked(api.updateProfile).mockRejectedValue(new Error("Nope"));
    const { onClose } = setup();

    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Nope"));
    expect(onClose).not.toHaveBeenCalled();
  });
});
