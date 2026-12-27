import type { Profile } from "../types";
import { get, send } from "./client";

// Profile refresh after an edit goes through the shared ["profile"] query
// invalidation (see ProfileEditModal) — no broadcast needed.
export const profileApi = {
  profile: () => get<Profile>("/api/profile"),
  updateProfile: (p: Profile) => send<Profile>("/api/profile", "PUT", p),
};
