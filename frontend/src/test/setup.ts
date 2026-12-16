import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// React Testing Library leaves the rendered tree in the document between
// tests unless told otherwise, which makes getByText ambiguous the moment two
// tests render the same component.
afterEach(cleanup);

// jsdom has no matchMedia; motion's useReducedMotion reads it. Stub it so
// tests are deterministic instead of relying on the library's internal guard.
if (!window.matchMedia) {
  window.matchMedia = ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}
