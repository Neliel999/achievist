import type { DiagnosticsLogLine } from "../../types";

/** One buffered log line, as shown and as bundled by "Copy diagnostics". */
export function fmtLogLine(line: DiagnosticsLogLine): string {
  return `${line.time} ${line.level.padEnd(8)} ${line.logger}: ${line.message}`;
}

export const LOG_PRE_CLASS =
  "mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-ink-900/70 p-3 text-[11px] leading-relaxed text-slate-300";
