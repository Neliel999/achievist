import { useEffect, useMemo, useState } from "react";
import type { Achievement } from "../../types";
import { filterAchievements, type SortKey, type StatusFilter } from "./gameDetailViewModel";

export function useGameDetailState(gameId: number, achsData: Achievement[] | undefined) {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [sort, setSort] = useState<SortKey>("default");

  useEffect(() => {
    setSearch("");
    setStatus("all");
    setSort("default");
  }, [gameId]);

  const visibleAchs = useMemo(
    () => filterAchievements(achsData, search, status, sort),
    [achsData, search, status, sort],
  );

  return { search, setSearch, status, setStatus, sort, setSort, visibleAchs };
}
