import type { Account, PlatformSchema } from "../types";
import { get, send } from "./client";

export const accountsApi = {
  platforms: () => get<PlatformSchema[]>("/api/platforms"),
  accounts: () => get<Account[]>("/api/accounts"),
  connectAccount: (body: { platform: string; external_id?: string; credentials: Record<string, string> }) =>
    send<{ id: number; status: string }>("/api/accounts", "POST", body),
  disconnectAccount: (id: number) => send<void>(`/api/accounts/${id}`, "DELETE"),
  syncAccount: (id: number) => send<{ status: string }>(`/api/accounts/${id}/sync`, "POST"),
};
