import type { Profile } from "../types";
import { get, send } from "./client";

// AppBackground fetches the profile once on mount, same as SummaryBar — but
// it has no props/callback wired to ProfileEditModal's save, so without this
// it'd stay stale until the next full page load. Broadcasting here instead
// of threading a callback through App/SummaryBar/ProfileEditModal keeps the
// background layer decoupled from where profile edits happen to live.
const profileUpdatedHandlers = new Set<(p: Profile) => void>();
export function onProfileUpdated(handler: (p: Profile) => void): () => void {
  profileUpdatedHandlers.add(handler);
  return () => {
    profileUpdatedHandlers.delete(handler);
  };
}
function notifyProfileUpdated(p: Profile) {
  profileUpdatedHandlers.forEach((h) => h(p));
}

export const profileApi = {
  profile: () => get<Profile>("/api/profile"),
  updateProfile: (p: Profile) =>
    send<Profile>("/api/profile", "PUT", p).then((saved) => {
      notifyProfileUpdated(saved);
      return saved;
    }),
};
