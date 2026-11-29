// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { subscribe } from "./api";
import { useCoreEvents } from "./state";
import type { DesktopEvent } from "../../packages/protocol";

vi.mock("./api", () => ({ call: vi.fn(), subscribe: vi.fn() }));
afterEach(() => { cleanup(); vi.useRealTimers(); vi.resetAllMocks(); });

test("bursts coalesce once and record events leave unrelated details and media fresh", async () => {
  vi.useFakeTimers();
  let receive: (...args: DesktopEvent) => void = () => {};
  vi.mocked(subscribe).mockImplementation(async (callback) => { receive = callback; return () => {}; });
  const client = new QueryClient();
  const keys = [
    ["game-statistics", "one", "v1"], ["game-statistics", "two", "v2"],
    ["playtime", "one"], ["game-details", "one", "v1"],
    ["game-media", "v1", "one"], ["library", "works"],
  ];
  keys.forEach((key) => client.setQueryData(key, {}));
  const invalidations = vi.spyOn(client, "invalidateQueries");
  const disconnect = vi.fn(), error = vi.fn();
  function Harness() { useCoreEvents(disconnect, error); return null; }
  render(<QueryClientProvider client={client}><Harness /></QueryClientProvider>);
  await act(async () => {});
  act(() => {
    for (let i = 0; i < 10; i++) receive("game_details", { work_id: "one", game_id: "v1", change: "records" });
  });
  expect(invalidations).not.toHaveBeenCalled();
  await act(async () => { await vi.advanceTimersByTimeAsync(60); });
  expect(invalidations).toHaveBeenCalledTimes(1);
  expect(keys.map((key) => client.getQueryState(key)?.isInvalidated)).toEqual([true, false, true, false, false, true]);
});
