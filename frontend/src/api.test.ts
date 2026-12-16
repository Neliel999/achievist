import { afterEach, describe, expect, it, vi } from "vitest";
import { api, onUnauthorized } from "./api";

/**
 * errorMessage() decides what server text becomes UI text (every modal shows
 * the thrown message verbatim). These pin its contract: FastAPI's `detail`
 * string wins, anything else falls back to the raw body, then the status —
 * and a 401 on a non-auth URL still fires the login-redirect hook.
 */

function stubFetch(status: number, body: string) {
  return vi.fn().mockResolvedValue({
    ok: status < 400,
    status,
    text: async () => body,
    json: async () => JSON.parse(body),
  } as Response);
}

async function thrownMessage(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    return (e as Error).message;
  }
  throw new Error("expected the call to reject");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api error messages", () => {
  it("surfaces the FastAPI detail string from a JSON error body", async () => {
    vi.stubGlobal(
      "fetch",
      stubFetch(400, JSON.stringify({ detail: "Device code expired. Start the flow again." })),
    );
    await expect(thrownMessage(api.xboxSetupPoll("stub-device-code"))).resolves.toBe(
      "Device code expired. Start the flow again.",
    );
  });

  it("falls back to the raw body when it is not JSON", async () => {
    vi.stubGlobal("fetch", stubFetch(502, "Bad gateway from the proxy"));
    await expect(thrownMessage(api.summary())).resolves.toBe("Bad gateway from the proxy");
  });

  it("falls back to the raw body when detail is not a string (422 list)", async () => {
    const body = JSON.stringify({ detail: [{ loc: ["body", "x"], msg: "field required" }] });
    vi.stubGlobal("fetch", stubFetch(422, body));
    await expect(thrownMessage(api.login("u", "p"))).resolves.toBe(body);
  });

  it("falls back to the status when the body is empty", async () => {
    vi.stubGlobal("fetch", stubFetch(500, ""));
    await expect(thrownMessage(api.summary())).resolves.toBe("500");
  });

  it("send() resolves undefined on 204", async () => {
    vi.stubGlobal("fetch", stubFetch(204, ""));
    await expect(api.deleteUser(1)).resolves.toBeUndefined();
  });

  it("a 401 on a non-auth URL fires the unauthorized handler; /api/auth/* is exempt", async () => {
    const handler = vi.fn();
    onUnauthorized(handler);
    vi.stubGlobal("fetch", stubFetch(401, JSON.stringify({ detail: "session expired" })));

    await thrownMessage(api.xboxSetupPoll("stub-device-code"));
    expect(handler).toHaveBeenCalledTimes(1);

    const authHandler = vi.fn();
    onUnauthorized(authHandler);
    await thrownMessage(api.login("u", "wrong-password"));
    expect(authHandler).not.toHaveBeenCalled();
  });
});
