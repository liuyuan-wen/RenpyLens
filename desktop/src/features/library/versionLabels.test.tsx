// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { subscribe } from "../../api";
import { useCoreEvents } from "../../state";

vi.mock("../../api", () => ({ subscribe: vi.fn(), call: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function Events() {
  useCoreEvents(vi.fn(), vi.fn());
  return null;
}

test("version label notifications update names in all cached views without refreshing library or records", async () => {
  const client = new QueryClient();
  const versions = [
    { game_id: "v1", version_label: "" },
    { game_id: "v2", version_label: "Keep me" },
  ];
  for (const selected of versions)
    client.setQueryData(["game-details", "work", selected.game_id], {
      versions,
      selected,
    });
  const other = { selected: versions[0], versions };
  client.setQueryData(["game-details", "other", ""], other);
  client.setQueryData(
    ["library", "works"],
    [
      { work_id: "work", game_id: "v1", version_label: "" },
      { work_id: "other", game_id: "v3", version_label: "Unchanged" },
    ],
  );
  client.setQueryData(["game-media", "v1", "work"], { items: [] });
  client.setQueryData(["game-media", "v3", "other"], { items: [] });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  vi.mocked(subscribe).mockResolvedValue(() => {});
  render(
    <QueryClientProvider client={client}>
      <Events />
    </QueryClientProvider>,
  );
  const event = vi.mocked(subscribe).mock.calls[0][0];
  for (const label of ["First edition", ""]) {
    await act(async () =>
      event("game_details", {
        work_id: "work",
        game_id: "v1",
        version_label: label,
      }),
    );
    for (const selected of versions)
      expect(
        client.getQueryData(["game-details", "work", selected.game_id]),
      ).toEqual({
        versions: [{ ...versions[0], version_label: label }, versions[1]],
        selected:
          selected.game_id === "v1"
            ? { ...selected, version_label: label }
            : selected,
      });
    expect(client.getQueryData(["library", "works"])).toEqual([
      { work_id: "work", game_id: "v1", version_label: label },
      { work_id: "other", game_id: "v3", version_label: "Unchanged" },
    ]);
  }
  expect(client.getQueryData(["game-details", "other", ""])).toBe(other);
  expect(
    client.getQueryState(["game-media", "v1", "work"])?.isInvalidated,
  ).toBe(true);
  expect(
    client.getQueryState(["game-media", "v3", "other"])?.isInvalidated,
  ).toBe(false);
  expect(
    invalidate.mock.calls.every(
      ([filters]) => JSON.stringify(filters?.queryKey) === '["game-media"]',
    ),
  ).toBe(true);
  client.clear();
});
