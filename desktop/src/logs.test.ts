import { expect, test, vi } from "vitest";
import { call } from "./api";
import { mergeLogPage, mergeLogs, readLogPage } from "./logs";

vi.mock("./api", () => ({ call: vi.fn() }));

test("incremental batches deduplicate IDs and retain ordering", () => {
  const row = (id: number) => ({
    id,
    time: id,
    message: String(id),
    session_id: "run",
  });
  expect(
    mergeLogs([row(2), row(1)], [row(2), row(3)]).map((item) => item.id),
  ).toEqual([1, 2, 3]);
});
test("frontend retention bounds count and UTF-8 bytes", () => {
  const rows = Array.from({ length: 5000 }, (_, id) => ({
    id,
    time: id,
    message: "文".repeat(1000),
  }));
  const result = mergeLogs([], rows);
  expect(result.length).toBeLessThanOrEqual(2000);
  expect(
    new TextEncoder().encode(
      result.map((item) => JSON.stringify(item)).join(""),
    ).length,
  ).toBeLessThanOrEqual(4 * 1024 * 1024);
  expect(result.at(-1)?.id).toBe(4999);
});

test("a log page contains 100 records even when their size exceeds one transport response", async () => {
  const message = "文".repeat(17000);
  const rows = Array.from({ length: 130 }, (_, index) => ({ id: index + 1, time: index, message }));
  vi.mocked(call).mockImplementation(async (_, params) => {
    const { before_id = 0, limit = 100 } = params as { before_id?: number; limit?: number };
    const matching = rows.filter(row => !before_id || row.id < before_id);
    const entries = matching.slice(-Math.min(limit, 80));
    return { entries, has_more: matching.length > entries.length, cursor: entries.at(-1)?.id ?? 0 } as never;
  });

  const page = await readLogPage({ disk: true });
  const visible = mergeLogPage(page.entries, [rows.at(-1)!]);
  expect(visible.map(row => row.id)).toEqual(rows.slice(30).map(row => row.id));
  expect(new TextEncoder().encode(JSON.stringify(visible)).length).toBeGreaterThan(4 * 1024 * 1024);
  expect(mergeLogs([], visible)).toHaveLength(100);
  expect(page.has_more).toBe(true);
  const oldest = await readLogPage({ before_id: visible[0].id });
  expect(oldest.entries.map(row => row.id)).toEqual(rows.slice(0, 30).map(row => row.id));
  expect(oldest.has_more).toBe(false);
});
