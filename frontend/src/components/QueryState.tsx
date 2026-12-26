import { ApiError } from "../api";

/**
 * The two states a data view renders when a query fails — one convention for
 * the whole app so the variants can't drift:
 *
 * - QueryError: the view has NO data. Full error, role="alert" so screen
 *   readers announce it.
 * - CachedDataWarning: the view still has cached content on screen and only
 *   the background refresh failed. Keep the content, warn quietly.
 */
export function QueryError({
  error,
  fallback,
  className = "",
}: {
  error: unknown;
  fallback: string;
  className?: string;
}) {
  return (
    <div role="alert" className={`text-sm text-red-400 ${className}`}>
      {error instanceof ApiError ? error.message : fallback}
    </div>
  );
}

/** A background refresh failed; the cached content above/below is still shown. */
export function CachedDataWarning({ className = "" }: { className?: string }) {
  return (
    <div role="status" className={`text-xs text-red-400 ${className}`}>
      Couldn't refresh — showing cached data.
    </div>
  );
}
