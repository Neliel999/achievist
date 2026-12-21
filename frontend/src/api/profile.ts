import type { Profile } from "../types";
import { get, notifyProfileUpdated, send } from "./client";

export const profileApi = {
  profile: () => get<Profile>("/api/profile"),
  updateProfile: (p: Profile) =>
    send<Profile>("/api/profile", "PUT", p).then((saved) => {
      notifyProfileUpdated(saved);
      return saved;
    }),
};
