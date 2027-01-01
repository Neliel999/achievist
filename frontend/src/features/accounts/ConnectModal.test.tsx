import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PlatformSchema } from "../../types";

// Only what the Xbox sign-in path touches: the modal's other flows have their
// own coverage, and every one of these would hit the network otherwise.
vi.mock("../../api", () => ({
  api: {
    xboxServiceStatus: vi.fn(),
    xboxSetup: vi.fn(),
    xboxSetupPoll: vi.fn(),
    connectAccount: vi.fn(),
    gogSubmitCode: vi.fn(),
  },
}));

// imported after the mock so the modules under test pick up the stub
const { api } = await import("../../api");
const { createQueryWrapper } = await import("../../lib/queryClient");
const { ConnectModal } = await import("./ConnectModal");

const mocked = vi.mocked(api);

const SCHEMA: PlatformSchema = { key: "xbox", label: "Xbox", auth_type: "oauth", fields: [] };
const DEVICE_CODE = "code/with+special=chars&more";
const EXPIRED = "Device code expired. Start the flow again.";

/**
 * The sign-in poll used to swallow every failure and keep asking, so an
 * expired/declined device code (a 400) or a lost admin session (a 403) left
 * the modal on "Waiting for sign-in…" forever, with no way to know what
 * happened. These pin down what replaced it: any non-pending answer ends the
 * loop and says why.
 *
 * Fake timers throughout — the poll waits 5s per round — and no waitFor/find*:
 * RTL only drives Jest's fake timers, so under Vitest they would hang. Every
 * step is an explicit act() around advanceTimersByTimeAsync, which also
 * flushes the microtasks the resolved promises queue.
 */
describe("ConnectModal Xbox sign-in", () => {
  let onConnected = vi.fn();

  async function tick(ms = 0) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  /** Open the modal, get a device code on screen, leave the poll waiting. */
  async function startSignIn() {
    render(<ConnectModal schema={SCHEMA} onClose={vi.fn()} onConnected={onConnected} />, {
      wrapper: createQueryWrapper(),
    });
    await tick(); // /api/xbox-service-status
    fireEvent.click(screen.getByRole("button", { name: "Sign in with Xbox" }));
    fireEvent.click(screen.getByRole("button", { name: "Start Xbox sign-in" }));
    await tick(); // /api/xbox-setup
    expect(screen.getByText("Waiting for sign-in…")).toBeInTheDocument();
  }

  beforeEach(() => {
    vi.useFakeTimers();
    onConnected = vi.fn();
    mocked.xboxServiceStatus.mockResolvedValue({ signed_in: true });
    mocked.xboxSetup.mockResolvedValue({
      user_code: "ABCD-1234",
      verification_uri: "https://microsoft.com/devicelogin",
      device_code: DEVICE_CODE,
      expires_in_seconds: 900,
      interval: 5,
      instructions: "",
    });
    mocked.connectAccount.mockResolvedValue({ id: 1, status: "connected" });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it("shows the backend's reason and stops polling when the code is rejected", async () => {
    mocked.xboxSetupPoll.mockRejectedValue(new Error(EXPIRED));

    await startSignIn();

    await tick(5000); // first poll round
    expect(mocked.xboxSetupPoll).toHaveBeenCalledWith(DEVICE_CODE);
    expect(mocked.xboxSetupPoll).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("alert")).toHaveTextContent(EXPIRED);
    expect(screen.queryByText("Waiting for sign-in…")).not.toBeInTheDocument();
    expect(onConnected).not.toHaveBeenCalled();

    await tick(60_000); // a dozen more intervals
    expect(mocked.xboxSetupPoll).toHaveBeenCalledTimes(1);
  });

  it("keeps polling while pending and finishes on done", async () => {
    mocked.xboxSetupPoll
      .mockResolvedValueOnce({ status: "pending" })
      .mockResolvedValueOnce({ status: "done", xuid: "2533000000000000" });

    await startSignIn();

    await tick(5000);
    expect(mocked.xboxSetupPoll).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Waiting for sign-in…")).toBeInTheDocument();
    expect(onConnected).not.toHaveBeenCalled();

    await tick(5000);
    expect(mocked.xboxSetupPoll).toHaveBeenCalledTimes(2);
    expect(mocked.connectAccount).toHaveBeenCalledWith({ platform: "xbox", credentials: {} });
    expect(onConnected).toHaveBeenCalledTimes(1);
  });

  it("treats an undocumented status as final instead of polling forever", async () => {
    mocked.xboxSetupPoll.mockResolvedValue({ status: "error" });

    await startSignIn();

    await tick(5000);
    expect(screen.getByText(/Sign-in failed/)).toBeInTheDocument();
    expect(screen.queryByText("Waiting for sign-in…")).not.toBeInTheDocument();

    await tick(20_000);
    expect(mocked.xboxSetupPoll).toHaveBeenCalledTimes(1);
  });

  it("URL-encodes the device code on the wire", async () => {
    // The real api module, not the mock above: this is about the query string.
    const { api: realApi } = await vi.importActual<typeof import("../../api")>("../../api");
    const fetchStub = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () => '{"status":"pending"}',
      json: async () => ({ status: "pending" }),
    });
    vi.stubGlobal("fetch", fetchStub);

    await realApi.xboxSetupPoll(DEVICE_CODE);

    expect(fetchStub).toHaveBeenCalledTimes(1);
    const url = String(fetchStub.mock.calls[0][0]);
    expect(url).toContain(`/api/xbox-setup-poll?device_code=${encodeURIComponent(DEVICE_CODE)}`);
    // Unencoded, the '+' '=' '&' would cut the query string apart.
    expect(url).not.toContain(DEVICE_CODE);
  });
});
