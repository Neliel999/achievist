import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { UserListItem } from "../../types";
import { FamilySection } from "./FamilySection";
import type { FamilySectionProps } from "./FamilySection";

const ALICE: UserListItem = {
  id: 1,
  username: "alice",
  display_name: "Alice",
  is_admin: true,
  avatar_url: null,
  created_at: "2026-01-01T00:00:00Z",
  share_stats: true,
};

const BOB: UserListItem = {
  id: 2,
  username: "bob",
  display_name: null,
  is_admin: false,
  avatar_url: null,
  created_at: "2026-01-02T00:00:00Z",
  share_stats: false,
};

function setup(overrides: Partial<FamilySectionProps> = {}) {
  const props: FamilySectionProps = {
    users: { isPending: false, isError: false, error: null, data: [ALICE, BOB] },
    creating: false,
    username: "",
    displayName: "",
    password: "",
    onUsernameChange: vi.fn(),
    onDisplayNameChange: vi.fn(),
    onPasswordChange: vi.fn(),
    onAddUser: vi.fn(),
    onRemove: vi.fn(),
    ...overrides,
  };
  render(<FamilySection {...props} />);
  return props;
}

describe("FamilySection", () => {
  it("lists members with display-name fallback and admin badge", () => {
    setup();
    expect(screen.getByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("bob")).toBeInTheDocument();
    expect(screen.getByText("Admin")).toBeInTheDocument();
  });

  it("asks to remove the clicked member", () => {
    const props = setup();
    fireEvent.click(screen.getByRole("button", { name: "Remove Alice" }));
    expect(props.onRemove).toHaveBeenCalledWith(ALICE);
  });

  it("shows the loading state while the members query is pending", () => {
    setup({ users: { isPending: true, isError: false, error: null, data: undefined } });
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });

  it("shows the fallback when the members query fails with no data", () => {
    setup({ users: { isPending: false, isError: true, error: new Error("nope"), data: undefined } });
    expect(screen.getByText("Could not load family accounts.")).toBeInTheDocument();
  });

  it("disables the add button when the password is under 8 characters", () => {
    const props = setup({ username: "alice", password: "short" });
    expect(screen.getByRole("button", { name: /add family member/i })).toBeDisabled();
    expect(props.onAddUser).not.toHaveBeenCalled();
  });

  it("disables the add button when the username is blank", () => {
    setup({ username: "   ", password: "longenough" });
    expect(screen.getByRole("button", { name: /add family member/i })).toBeDisabled();
  });

  it("enables the add button with a non-blank username and an 8+ character password", () => {
    setup({ username: "alice", password: "longenough" });
    expect(screen.getByRole("button", { name: /add family member/i })).toBeEnabled();
  });

  it("shows the creating state and disables the add button while creating", () => {
    setup({ username: "alice", password: "longenough", creating: true });
    const button = screen.getByRole("button", { name: /creating…/i });
    expect(button).toBeDisabled();
  });

  it("wires the form inputs and submit handler", () => {
    const props = setup({ username: "alice", displayName: "Alice", password: "longenough" });

    fireEvent.change(screen.getByPlaceholderText("Username"), { target: { value: "bob" } });
    fireEvent.change(screen.getByPlaceholderText("Display name (optional)"), {
      target: { value: "Bob" },
    });
    fireEvent.change(screen.getByPlaceholderText("Password (8+ characters)"), {
      target: { value: "secret123" },
    });
    expect(props.onUsernameChange).toHaveBeenCalledWith("bob");
    expect(props.onDisplayNameChange).toHaveBeenCalledWith("Bob");
    expect(props.onPasswordChange).toHaveBeenCalledWith("secret123");

    fireEvent.submit(screen.getByPlaceholderText("Username").closest("form")!);
    expect(props.onAddUser).toHaveBeenCalledTimes(1);
  });
});
