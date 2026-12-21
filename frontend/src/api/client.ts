import type { Profile } from "../types";

/**
 * The transport layer — the only module in src/ that calls `fetch` (enforced
 * by the guard-rail scan in src/test/guardrails.test.ts). The domain modules
 * in this directory (auth.ts, games.ts, …) build their endpoints on the
 * get()/send() wrappers exported here.
 */

// Session cookie expiring mid-use (or never having been set) surfaces as a
// 401 from any endpoint. Rather than have every page handle that specially,
// AuthGate registers a handler here once that bounces back to the login
// screen — /api/auth/* calls themselves are exempt, since a wrong password
// legitimately 401s and shouldn't trigger a "session expired" bounce.
let unauthorizedHandler: (() => void) | null = null;
export function onUnauthorized(handler: () => void) {
  unauthorizedHandler = handler;
}
function reportIfUnauthorized(url: string, status: number) {
  if (status === 401 && !url.startsWith("/api/auth/")) unauthorizedHandler?.();
}

// AppBackground fetches the profile once on mount, same as SummaryBar — but
// it has no props/callback wired to ProfileEditModal's save, so without this
// it'd stay stale until the next full page load. Broadcasting here instead
// of threading a callback through App/SummaryBar/ProfileEditModal keeps the
// background layer decoupled from where profile edits happen to live.
const profileUpdatedHandlers = new Set<(p: Profile) => void>();
export function onProfileUpdated(handler: (p: Profile) => void): () => void {
  profileUpdatedHandlers.add(handler);
  return () => {
    profileUpdatedHandlers.delete(handler);
  };
}
export function notifyProfileUpdated(p: Profile) {
  profileUpdatedHandlers.forEach((h) => h(p));
}

// The API explains failures in a `detail` string ("Device code expired. Start
// the flow again."). Surface that instead of the JSON envelope or a bare
// status, and fall back to the status only when the body says nothing useful.
async function errorMessage(r: Response): Promise<string> {
  const raw = await r.text();
  try {
    const detail = JSON.parse(raw).detail;
    // FastAPI sends a list of objects for 422s; the raw body reads better.
    if (typeof detail === "string" && detail) return detail;
  } catch {
    /* not JSON: the body is already the message */
  }
  return raw || `${r.status}`;
}

// Non-2xx responses throw this. `status` lets callers tell error classes
// apart (e.g. only a 404 no-match prompts for a retry) while `message` is the
// server's `detail` string.
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) {
    reportIfUnauthorized(url, r.status);
    throw new ApiError(r.status, await errorMessage(r));
  }
  return r.json() as Promise<T>;
}

export async function send<T>(url: string, method: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    reportIfUnauthorized(url, r.status);
    throw new ApiError(r.status, await errorMessage(r));
  }
  if (r.status === 204) return undefined as T;
  return r.json().catch(() => undefined) as Promise<T>;
}

// ?ids=1&ids=2 — repeated params, as the grouping endpoints expect.
export function idsQuery(ids: number[]): string {
  return ids.map((id) => `ids=${id}`).join("&");
}
