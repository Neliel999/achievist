import type { ReactNode } from "react";
import { ApiError } from "../api";
import { CachedDataWarning, QueryError } from "./QueryState";

/**
 * The shared decision tree every data view used to hand-roll:
 *
 * - no data yet and still pending → caller's loading view (default: centered
 *   muted "Loading…"; pass `null` to render nothing)
 * - failed with no data           → full error (`QueryError`, role="alert")
 * - failed with cached data       → `CachedDataWarning` + children(data)
 * - otherwise                     → children(data)
 *
 * `data === undefined` (not falsiness) is what means "nothing cached yet", so
 * empty arrays/strings still render through the children render-prop. The
 * render-prop receives data narrowed to defined, so consumers don't repeat
 * null checks.
 */
export type QueryBoundaryProps<T> = {
  isPending: boolean;
  isError: boolean;
  error: unknown;
  data: T | undefined;
  fallback: string;
  /** Extra classes for the default full-error view (ignored by renderError). */
  className?: string;
  /** Extra classes for the cached-data warning. */
  warningClassName?: string;
  /** Loading view; defaults to centered muted "Loading…". Pass null for none. */
  loading?: ReactNode;
  /**
   * Replace the default full-error markup. Receives the message QueryError
   * would show (ApiError.message, else fallback) so error formatting stays in
   * one place; custom views must keep role="alert".
   */
  renderError?: (message: string) => ReactNode;
  children: (data: NonNullable<T>) => ReactNode;
};

export function QueryBoundary<T>({
  isPending,
  isError,
  error,
  data,
  fallback,
  className,
  warningClassName,
  loading,
  renderError,
  children,
}: QueryBoundaryProps<T>): ReactNode {
  const loadingView =
    loading === undefined ? <div className="py-16 text-center text-muted">Loading…</div> : loading;

  if (data === undefined || data === null) {
    if (isPending) return <>{loadingView}</>;
    if (isError) {
      if (renderError) {
        return <>{renderError(error instanceof ApiError ? error.message : fallback)}</>;
      }
      return <QueryError error={error} fallback={fallback} className={className} />;
    }
    // Neither pending nor failed, yet still no data — nothing to render.
    return <>{loadingView}</>;
  }

  const content = children(data as NonNullable<T>);
  if (isError) {
    return (
      <>
        <CachedDataWarning className={warningClassName} />
        {content}
      </>
    );
  }
  return <>{content}</>;
}
