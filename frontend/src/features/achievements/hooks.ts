import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { api } from "../../api";
import type { AchievementSearchQuery } from "../../api";

export type AchievementSearchParams = Omit<AchievementSearchQuery, "page">;

/**
 * Paginated achievement search (`GET /api/achievements/search`). The filter
 * params (including the debounced query) are the query key, so changing any
 * filter starts a fresh first page; subsequent pages come from the
 * infinite-query cursor. Previous results stay rendered while a new filter
 * combination loads.
 */
export function useAchievementSearch(params: AchievementSearchParams) {
  return useInfiniteQuery({
    queryKey: ["achievements", params],
    queryFn: ({ pageParam }) => api.searchAchievements({ ...params, page: pageParam }),
    initialPageParam: 1,
    getNextPageParam: (lastPage) =>
      lastPage.page * lastPage.page_size < lastPage.total ? lastPage.page + 1 : undefined,
    placeholderData: keepPreviousData,
  });
}
