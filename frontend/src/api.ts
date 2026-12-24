/**
 * Barrel for the API layer. The implementation lives in src/api/ — client.ts
 * owns `fetch` (guard-railed), one module per domain builds its endpoints, and
 * index.ts composes them into the single `api` object. Pages keep importing
 * { api, ApiError, onUnauthorized, onProfileUpdated } from here, so the
 * internal split never touches call sites.
 */
export { api, ApiError, onProfileUpdated, onUnauthorized } from "./api/index";
export type { AchievementSearchQuery, GamesQuery } from "./api/index";
