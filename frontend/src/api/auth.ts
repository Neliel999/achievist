import type { AuthLoginResponse, AuthSetupResponse, AuthStatus, StatusOk } from "../types";
import { get, send } from "./client";

export const authApi = {
  authStatus: () => get<AuthStatus>("/api/auth/status"),
  authSetup: (username: string, password: string) =>
    send<AuthSetupResponse>("/api/auth/setup", "POST", { username, password }),
  login: (username: string, password: string) =>
    send<AuthLoginResponse>("/api/auth/login", "POST", { username, password }),
  logout: () => send<StatusOk>("/api/auth/logout", "POST"),
};
