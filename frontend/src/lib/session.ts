/**
 * Session generation — a monotonic counter bumped by auth.tsx's endSession
 * whenever a user session ends (logout or a 401).
 *
 * Async continuations that started before the session ended (an in-flight
 * `syncProgress` poll, a `syncAll` request) capture the generation they
 * started under and compare it against the current one before writing to app
 * state. TanStack's cache clear discards their query results, but it cannot
 * stop the underlying promise from resolving — without the guard, those late
 * continuations would recreate the progress state endSession just cleared.
 */
let generation = 0;

/** Ends the current session: every subsequent write guarded by a captured generation is dropped. */
export function endUserSession() {
  generation++;
}

/** The generation a write must match to be allowed through. */
export function sessionGeneration() {
  return generation;
}
