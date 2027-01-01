import { useState } from "react";
import { useToast } from "../../lib/toast";
import { useCoverRefresh } from "./hooks";

export function useCoversSection() {
  const [refreshing, setRefreshing] = useState(false);
  const coverRefresh = useCoverRefresh();
  const toast = useToast();

  function refreshCovers() {
    setRefreshing(true);
    coverRefresh.mutate(undefined, {
      onSuccess: () => toast.info("Cover refresh started — this can take a few minutes for a large library."),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      onSettled: () => setTimeout(() => setRefreshing(false), 1500),
    });
  }

  return { refreshing, onRefresh: refreshCovers };
}
