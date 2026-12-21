import type { User, UserListItem } from "../types";
import { get, send } from "./client";

export const usersApi = {
  users: () => get<UserListItem[]>("/api/users"),
  createUser: (body: { username: string; password: string; display_name?: string; is_admin?: boolean }) =>
    send<User>("/api/users", "POST", body),
  deleteUser: (id: number) => send<void>(`/api/users/${id}`, "DELETE"),
};
