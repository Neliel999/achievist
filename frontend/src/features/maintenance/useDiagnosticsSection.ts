import { useState } from "react";
import { useToast } from "../../lib/toast";
import { useCopyDiagnostics, useDiagnostics, useDiagnosticsLogs } from "./hooks";

export function useDiagnosticsSection() {
  const [level, setLevel] = useState("WARNING");
  const info = useDiagnostics();
  const logs = useDiagnosticsLogs(level);
  const copy = useCopyDiagnostics();
  const toast = useToast();
  const loading = info.isFetching || logs.isFetching;

  function refresh() {
    void info.refetch();
    void logs.refetch();
  }

  function copyDiagnostics() {
    // Same level as the panel shows, so the copied bundle matches what the
    // admin is looking at.
    copy.mutate(
      { level, info: info.data ?? null },
      {
        onSuccess: (warning) => {
          if (warning) toast.error(warning);
          else toast.success("Diagnostics copied — paste them into the report");
        },
        onError: (e) => toast.error(String(e instanceof Error ? e.message : e)),
      },
    );
  }

  return {
    level,
    onLevelChange: setLevel,
    info,
    logs,
    loading,
    copying: copy.isPending,
    onRefresh: refresh,
    onCopyDiagnostics: copyDiagnostics,
  };
}
