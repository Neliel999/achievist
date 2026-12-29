import { useState } from "react";
import type { UserListItem } from "../../types";
import { useToast } from "../../lib/toast";
import { useCreateUser, useDeleteUser, useUsers } from "./hooks";

export function useFamilySection() {
  const users = useUsers();
  const createUser = useCreateUser();
  const deleteUser = useDeleteUser();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const toast = useToast();

  function addUser(e: React.FormEvent) {
    e.preventDefault();
    const submitted = username.trim();
    createUser.mutate(
      { username: submitted, password, display_name: displayName.trim() || undefined },
      {
        onSuccess: () => {
          toast.success(`${submitted} can now log in`);
          setUsername("");
          setPassword("");
          setDisplayName("");
        },
        onError: (err) => toast.error(String(err instanceof Error ? err.message : err)),
      },
    );
  }

  function remove(u: UserListItem) {
    if (!confirm(`Delete ${u.username}'s account? Their games, achievements, and connected accounts go with it.`)) return;
    deleteUser.mutate(u.id, {
      onSuccess: () => toast.success(`${u.username} deleted`),
      onError: (err) => toast.error(String(err instanceof Error ? err.message : err)),
    });
  }

  return {
    users,
    creating: createUser.isPending,
    username,
    displayName,
    password,
    onUsernameChange: setUsername,
    onDisplayNameChange: setDisplayName,
    onPasswordChange: setPassword,
    onAddUser: addUser,
    onRemove: remove,
  };
}
