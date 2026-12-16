import { useEffect, useRef, useState } from "react";

/** Debounced copy of a fast-changing value (search boxes). */
export function useDebounce<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  const ref = useRef<number | undefined>(undefined);
  useEffect(() => {
    window.clearTimeout(ref.current);
    ref.current = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(ref.current);
  }, [value, ms]);
  return debounced;
}
