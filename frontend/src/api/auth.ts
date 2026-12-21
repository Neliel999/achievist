import type { AuthStatus, User } from "../types";
import { get, send } from "./client";

export const authApi = {
  authStatus: () => get<AuthStatus>("/api/auth/status"),
  authSetup: (username: string, password: string) =>
    send<User>("/api/auth/setup", "POST", { username, password }),
  login: (username: string, password: string) =>
    send<User>("/api/auth/login", "POST", { username, password }),
  logout: () => send<{ status: string }>("/api/auth/logout", "POST"),
};
