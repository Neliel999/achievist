import type { XboxSetupPollResponse, XboxSetupResponse } from "../types";
import { get, send } from "./client";

// Backend service sign-in for platform lookups (public profiles, trophies) —
// the device-code / paste-the-code flows behind the Connect modal.
export const serviceAuthApi = {
  // Xbox backend sign-in (used to look up public profiles by gamertag)
  xboxServiceStatus: () => get<{ signed_in: boolean }>("/api/xbox-service-status"),
  // Admin-only device-code sign-in: it re-points the install-wide refresh
  // token. device_code carries '+'/'='/'/' characters, so it must be encoded.
  xboxSetup: () => get<XboxSetupResponse>("/api/xbox-setup"),
  xboxSetupPoll: (deviceCode: string) =>
    get<XboxSetupPollResponse>(`/api/xbox-setup-poll?device_code=${encodeURIComponent(deviceCode)}`),

  // PlayStation backend service credential (used to look up public trophies by Online ID)
  psnServiceStatus: () => get<{ signed_in: boolean }>("/api/psn-service-status"),
  psnServiceTicket: (npsso: string) =>
    send<{ status: string }>("/api/psn-service-ticket", "POST", { npsso }),

  // GOG sign-in: paste-the-code flow (GOG's public Galaxy client has a fixed
  // redirect_uri, so the user copies ?code=... from GOG's on_login_success page)
  gogSetup: () => get<{ authorize_url: string }>("/api/gog-setup"),
  gogSubmitCode: (code: string) =>
    send<{ status: string; id: number; external_id: string; username?: string | null }>(
      "/api/gog-setup",
      "POST",
      { code },
    ),
};
