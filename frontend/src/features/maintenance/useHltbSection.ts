import { useState } from "react";
import { useToast } from "../../lib/toast";
import { useHltbRefresh } from "./hooks";

export function useHltbSection() {
  const [refreshing, setRefreshing] = useState(false);
  const hltbRefresh = useHltbRefresh();
  const toast = useToast();

  function refreshHltb() {
    setRefreshing(true);
    hltbRefresh.mutate(undefined, {
      onSuccess: () =>
        toast.info("Time-to-beat refresh started — this can take a few minutes for a large library."),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      onSettled: () => setTimeout(() => setRefreshing(false), 1500),
    });
  }

  return { refreshing, onRefresh: refreshHltb };
}
