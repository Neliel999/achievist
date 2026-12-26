import { useQuery } from "@tanstack/react-query";
import { api } from "../../api";

/** The all-time statistics dashboard payload (`GET /api/statistics`). */
export function useStatistics() {
  return useQuery({ queryKey: ["statistics"], queryFn: () => api.statistics() });
}
