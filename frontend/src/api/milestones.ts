import type { ChaseListItem, MilestonesResponse } from "../types";
import { get } from "./client";

export const milestonesApi = {
  milestones: () => get<MilestonesResponse>("/api/milestones"),
  chaseList: () => get<ChaseListItem[]>("/api/chase-list"),
};
