// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { subscribe } from "./api";
import { useCoreEvents } from "./state";

vi.mock("./api", () => ({ subscribe: vi.fn(), call: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function Events() {
  useCoreEvents(vi.fn(), vi.fn());
  return null;
}

test("favorite notifications patch every cached version without invalidating unrelated data", async () => {
  const client = new QueryClient();
  const list = [
    { work_id: "work", favorite: false },
    { work_id: "other", favorite: true },
  ];
  client.setQueryData(["library", "works"], list);
  const installations = [{ game_id: "install", game_version: "1.0" }];
  client.setQueryData(["library", "installations"], installations);
  for (const version of ["", "v1", "v2"])
    client.setQueryData(["game-details", "work", version], {
      work_id: "work",
      favorite: false,
      selected: { game_id: version },
    });
  const otherDetails = { work_id: "other", favorite: true };
  client.setQueryData(["game-details", "other", ""], otherDetails);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  vi.mocked(subscribe).mockResolvedValue(() => {});
  render(
    <QueryClientProvider client={client}>
      <Events />
    </QueryClientProvider>,
  );
  const event = vi.mocked(subscribe).mock.calls[0][0];
  for (const favorite of [true, false]) {
    await act(async () =>
      event("game_details", {
        work_id: "work",
        game_id: "",
        favorite,
      }),
    );
    expect(client.getQueryData(["library", "works"])).toEqual([
      { work_id: "work", favorite },
      list[1],
    ]);
    for (const version of ["", "v1", "v2"])
      expect(client.getQueryData(["game-details", "work", version])).toEqual({
        work_id: "work",
        favorite,
        selected: { game_id: version },
      });
    expect(client.getQueryData(["game-details", "other", ""])).toBe(
      otherDetails,
    );
    expect(client.getQueryData(["library", "installations"])).toBe(
      installations,
    );
  }
  expect(invalidate).not.toHaveBeenCalled();
  // A notification without a partial update retains the regular reload path.
  await act(async () =>
    event("game_details", { work_id: "work", game_id: "v1" }),
  );
  await waitFor(() => expect(invalidate).toHaveBeenCalledTimes(1));
  expect(client.getQueryState(["game-details", "work", "v1"])?.isInvalidated).toBe(true);
  expect(client.getQueryState(["library", "works"])?.isInvalidated).toBe(true);
  expect(client.getQueryState(["game-details", "other", ""])?.isInvalidated).toBe(false);
  client.clear();
});

test("an older in-flight list response cannot undo a pending favorite change", async () => {
  const { renderHook } = await import("@testing-library/react");
  const { useWorkFavorite } = await import("./libraryFavorites");
  const { call } = await import("./api");
  const client = new QueryClient();
  const old = [{ work_id: "work", favorite: false }];
  client.setQueryData(["library", "works"], old);
  let finishList!: (rows: typeof old) => void;
  const reading = client
    .fetchQuery({
      queryKey: ["library", "works"],
      queryFn: () =>
        new Promise<typeof old>((resolve) => {
          finishList = resolve;
        }),
    })
    .catch(() => {});
  let finishSave!: () => void;
  vi.mocked(call).mockImplementation(
    () =>
      new Promise((resolve) => {
        finishSave = () => resolve({ updated: true } as never);
      }),
  );
  const { result } = renderHook(() => useWorkFavorite(vi.fn()), {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
  let saving!: Promise<void>;
  await act(async () => {
    saving = result.current.setFavorite("work", true);
  });
  await waitFor(() => expect(finishSave).toBeTypeOf("function"));
  await act(async () => {
    finishList(old);
    await reading;
  });
  expect(client.getQueryData(["library", "works"])).toEqual([
    { work_id: "work", favorite: true },
  ]);
  await act(async () => {
    finishSave();
    await saving;
  });
  expect(client.getQueryData(["library", "works"])).toEqual([
    { work_id: "work", favorite: true },
  ]);
  expect(result.current.pending.size).toBe(0);
  client.clear();
});
