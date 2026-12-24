import type { Stats, Summary } from "../types";
import { get } from "./client";

export const statsApi = {
  summary: () => get<Summary>("/api/summary"),
  statistics: () => get<Stats>("/api/statistics"),
};
