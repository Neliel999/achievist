import { useToast } from "../../lib/toast";
import { useBackups, useCreateBackup, useDeleteBackup } from "./hooks";

export function useBackupsSection() {
  const backupsQuery = useBackups();
  const createBackup = useCreateBackup();
  const deleteBackup = useDeleteBackup();
  const toast = useToast();
  const backups = backupsQuery.data;
  const keepCount = backups?.keep_count ?? 14;
  const intervalHours = backups?.interval_hours ?? 24;

  function createNow() {
    createBackup.mutate(undefined, {
      onSuccess: () => toast.success("Backup created"),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
    });
  }

  function remove(filename: string) {
    if (!confirm(`Delete backup ${filename}?`)) return;
    deleteBackup.mutate(filename, {
      onSuccess: () => toast.success("Backup deleted"),
      onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
    });
  }

  return {
    backups: backupsQuery,
    keepCount,
    intervalHours,
    creating: createBackup.isPending,
    onCreateNow: createNow,
    onRemove: remove,
  };
}
