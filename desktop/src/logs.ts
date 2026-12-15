import type { Log } from "./domain";
import { call } from "./api";
import type { CommandParams } from "../../packages/protocol";

export const LOG_PAGE_SIZE = 100;
const LOG_CACHE_COUNT = 2000;
const LOG_CACHE_BYTES = 4 * 1024 * 1024;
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
const logKey = (row: Log) => `${row.session_id ?? ""}:${row.id}`;

function orderLogs(previous: Log[], incoming: Log[]): Log[] {
  const rows = new Map<string, Log>();
  for (const row of [...previous, ...incoming])
    rows.set(logKey(row), row);
  return [...rows.values()].sort((a, b) => a.id - b.id);
}

type LogIndex = { bytes: number; entries: Map<string, { row: Log; bytes: number }> };
const logIndexes = new WeakMap<Log[], LogIndex>();

export function mergeLogs(previous: Log[] = [], incoming: Log[] = []): Log[] {
  const cached = logIndexes.get(previous);
  const index: LogIndex = cached ?? { bytes: 0, entries: new Map() };
  const batch = new Map<string, Log>();
  if (!cached) for (const row of previous) batch.set(logKey(row), row);
  for (const row of incoming) batch.set(logKey(row), row);

  const added: Log[] = [];
  let replaced = false;
  for (const [key, row] of batch) {
    const existing = index.entries.get(key);
    if (existing?.row === row) continue;
    const bytes = encoder.encode(JSON.stringify(row)).length;
    index.bytes += bytes - (existing?.bytes ?? 0);
    index.entries.set(key, { row, bytes });
    if (existing) replaced = true;
    else added.push(row);
  }
  if (cached && !replaced && !added.length) return previous;

  const retained = !cached ? [] : replaced
    ? previous.map(row => index.entries.get(logKey(row))!.row)
    : previous;
  added.sort((a, b) => a.id - b.id);
  let sorted: Log[];
  if (!retained.length || !added.length || retained.at(-1)!.id <= added[0].id) {
    sorted = retained.concat(added);
  } else {
    sorted = [];
    let left = 0, right = 0;
    while (left < retained.length && right < added.length) {
      if (retained[left].id <= added[right].id) sorted.push(retained[left++]);
      else sorted.push(added[right++]);
    }
    sorted = sorted.concat(retained.slice(left), added.slice(right));
  }
  let first = 0;
  while (sorted.length - first > LOG_CACHE_COUNT ||
      (index.bytes > LOG_CACHE_BYTES && sorted.length - first > LOG_PAGE_SIZE)) {
    const key = logKey(sorted[first++]);
    index.bytes -= index.entries.get(key)!.bytes;
    index.entries.delete(key);
  }
  const next = first ? sorted.slice(first) : sorted;
  // The index belongs to the latest snapshot. Branching from an older array
  // rebuilds it without changing the published rows.
  logIndexes.delete(previous);
  logIndexes.set(next, index);
  return next;
}

function logPageTail(rows: Log[]) {
  if (rows.length <= LOG_PAGE_SIZE) return rows;
  // The current run arrives in increasing ID order. Each input's newest
  // page already excludes entries that cannot reach the combined page.
  for (let i = 1; i < rows.length; i++) {
    if (rows[i - 1].id >= rows[i].id) return rows;
  }
  return rows.slice(-LOG_PAGE_SIZE);
}

export function mergeLogPage(previous: Log[] = [], incoming: Log[] = []): Log[] {
  return orderLogs(logPageTail(previous), logPageTail(incoming)).slice(-LOG_PAGE_SIZE);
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
