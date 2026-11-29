import type { Log } from "./domain";
import { call } from "./api";
import type { CommandParams } from "../../packages/protocol";

export const LOG_PAGE_SIZE = 100;
export const logModules = [
  "system",
  "settings",
  "library",
  "game",
  "services",
  "translation",
  "tasks",
  "workbench",
  "desktop",
  "plugins",
  "storage",
  "network",
];
const encoder = new TextEncoder();
export function frontendFailure(value: unknown, fallback = "") {
  const error = value as { name?: unknown; stack?: unknown } | null;
  const stack = typeof error?.stack === "string" ? error.stack : fallback;
  const locations = stack.split("\n").slice(0, 40).flatMap(line => {
    const match = line.match(/(?:at\s+)?([^@()]*?)[@(\s]((?:https?|tauri|file|asset):\/\/[^\s)]+|\/[^\s)]+):(\d+):(\d+)\)?$/);
    if (!match) return [];
    const path = match[2].split(/[?#]/)[0];
    return [{ file: path.split("/").at(-1) || "", line: Number(match[3]), column: Number(match[4]),
      function: match[1].trim().replace(/^at\s+/, "").slice(0, 120) }];
  });
  return { message: stack, error_type: typeof error?.name === "string" && /^[\w.]{1,80}$/.test(error.name) ? error.name : "Error", locations };
}
function orderLogs(previous: Log[], incoming: Log[]): Log[] {
  const rows = new Map<string, Log>();
  for (const row of [...previous, ...incoming])
    rows.set(`${row.session_id ?? ""}:${row.id}`, row);
  return [...rows.values()].sort((a, b) => a.id - b.id);
}

export function mergeLogs(previous: Log[] = [], incoming: Log[] = []): Log[] {
  const sorted = orderLogs(previous, incoming).slice(-2000);
  let bytes = 0;
  for (let i = sorted.length - 1; i >= 0; i--) {
    bytes += encoder.encode(JSON.stringify(sorted[i])).length;
    if (bytes > 4 * 1024 * 1024 && sorted.length - i > LOG_PAGE_SIZE) return sorted.slice(i + 1);
  }
  return sorted;
}

export function mergeLogPage(previous: Log[] = [], incoming: Log[] = []): Log[] {
  return orderLogs(previous, incoming).slice(-LOG_PAGE_SIZE);
}

export async function readLogPage(params: CommandParams["logs.query"], signal?: AbortSignal) {
  const options = { signal };
  const page = await call("logs.query", { ...params, limit: LOG_PAGE_SIZE }, options);
  let entries = page.entries;
  let hasMore = page.has_more;
  // The live buffer may have evicted saved entries. History requests can read
  // them, and a size-limited transport batch can be continued by its oldest ID.
  let checkDisk = !params.disk && !params.before_id && !hasMore && (entries[0]?.id ?? 0) > 1;
  while (entries.length && (checkDisk || (hasMore && entries.length < LOG_PAGE_SIZE))) {
    const remaining = LOG_PAGE_SIZE - entries.length;
    const older = await call("logs.query", {
      ...params, before_id: entries[0].id, limit: Math.max(1, remaining),
    }, options);
    checkDisk = false;
    if (!remaining) {
      hasMore = older.entries.length > 0;
      break;
    }
    hasMore = older.has_more;
    if (!older.entries.length) break;
    entries = [...older.entries, ...entries];
  }
  return { ...page, entries, has_more: hasMore };
}
