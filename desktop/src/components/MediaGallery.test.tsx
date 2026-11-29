// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import MediaGallery from "./MediaGallery";
import { UiProvider } from "../ui";
import { call, native } from "../api";
import type {
  LibraryGame,
  LibraryMedia,
  MediaItem,
} from "../../../packages/protocol";

vi.mock("../api", () => ({
  call: vi.fn(),
  subscribe:async()=>()=>{},
  native: {
    imageUrl: (path: string) => `http://rl-media.localhost/${path}`,
    chooseFile: vi.fn(),
  },
}));
let observers: IntersectionObserverCallback[];
beforeEach(() => {
  observers = [];
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: IntersectionObserverCallback) {
        observers.push(callback);
      }
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("matchMedia", () => ({
    addEventListener() {},
    removeEventListener() {},
  }));
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

const game = { game_id: "game", title: "Astreon" } as LibraryGame;
const item = (id: string): MediaItem => ({
  id,
  source: "vndb",
  sources: ["vndb"],
  external_id: "v52777",
  kind: "cover",
  kinds: ["cover"],
  label: id,
  url: `https://example.org/${id}.png`,
  thumbnail_url: "",
  width: 2560,
  height: 1440,
  releases: [],
  original_available: true,
  selected: false,
});
function setup(change?: (media: LibraryMedia) => void, workId?: string) {
  const media: LibraryMedia = {
    items: ["one", "two", "three", "four"].map(item),
    sources: [],
    bindings: [],
    running: false,
    selected_id: "",
    manual: false,
  };
  change?.(media);
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (method === "games.media.providers")
      return [
        { id: "vndb", name: "VNDB" },
        { id: "steam", name: "Steam" },
      ] as never;
    if (method === "games.media.list" || method === "games.works.media")
      return structuredClone(media) as never;
    if (method === "games.media.image")
      return {
        path: `${params.candidate_id}-${params.thumbnail ? "thumb" : "original"}.png`,
        width: 2560,
        height: 1440,
        original_available: true,
      } as never;
    if (method === "games.media.search")
      return {
        matches: [
          {
            provider: params.provider,
            external_id: params.provider === "vndb" ? "v52777" : "12345",
            title: "Astreon",
            aliases: [],
            developers: ["NoGlory"],
            app_type: "game",
          },
        ],
      } as never;
    if (method === "games.media.bind") {
      media.bindings = [
        ...media.bindings.filter(
          (binding) => binding.provider !== params.provider,
        ),
        {
          provider: params.provider,
          external_id: params.external_id,
          title: "Astreon",
          aliases: [],
          developers: ["NoGlory"],
          app_type: "game",
          confirmed: true,
        },
      ];
      return { bound: true } as never;
    }
    if (method === "games.media.select") {
      media.selected_id = params.candidate_id;
      media.manual = true;
      media.items.forEach(
        (item) =>
          (item.selected =
            (item.candidate_id || item.id) === params.candidate_id),
      );
    }
    if (method === "games.set_cover" && !params.path) media.manual = false;
    if (method === "games.media.delete") {
      media.items = media.items.filter(
        (item) => (item.candidate_id || item.id) !== params.candidate_id,
      );
      if (!media.items.some((item) => item.selected)) {
        media.selected_id = "";
        media.manual = false;
      }
      return { removed: true } as never;
    }
    return {} as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <UiProvider>
        <MediaGallery game={game} onClose={vi.fn()} workId={workId} />
      </UiProvider>
    </QueryClientProvider>,
  );
  return media;
}

test("selecting one image leaves the other image actions available", async () => {
  setup();
  const buttons = await screen.findAllByRole("button", { name: "Set as cover" });
  const original = vi.mocked(call).getMockImplementation()!;
  let finish: () => void = () => {};
  vi.mocked(call).mockImplementation(async (...args) => {
    if (args[0] === "games.media.select") await new Promise<void>((resolve) => { finish = resolve; });
    return original(...args);
  });
  fireEvent.click(buttons[0]);
  expect(buttons[0]).toHaveProperty("disabled", true);
  expect(buttons[1]).toHaveProperty("disabled", false);
  await act(async () => finish());
});

async function openSearch() {
  await act(async () => {
    fireEvent.click(
      await screen.findByRole("button", { name: "Search online" }),
    );
  });
}

test("only visible thumbnails and current plus adjacent originals load; keyboard switches images", async () => {
  setup();
  await screen.findByRole("button", { name: "one" });
  expect(
    vi
      .mocked(call)
      .mock.calls.some(([method]) => method === "games.media.image"),
  ).toBe(false);
  await act(async () =>
    observers[0](
      [{ isIntersecting: true } as IntersectionObserverEntry],
      {} as IntersectionObserver,
    ),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.image", {
      game_id: "game",
      candidate_id: "one",
      thumbnail: true,
    }, { signal: expect.any(AbortSignal) }),
  );
  expect(call).not.toHaveBeenCalledWith("games.media.image", {
    game_id: "game",
    candidate_id: "four",
    thumbnail: true,
  }, { signal: expect.any(AbortSignal) });
  fireEvent.click(screen.getByRole("button", { name: "one" }));
  const preview = await screen.findByRole("dialog", { name: "one" });
  await waitFor(() =>
    expect(within(preview).getByRole("img").getAttribute("src")).toContain(
      "one-original.png",
    ),
  );
  fireEvent.keyDown(preview, { key: "ArrowRight" });
  await waitFor(() =>
    expect(screen.getByRole("dialog", { name: "two" })).toBeTruthy(),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.image", {
      game_id: "game",
      candidate_id: "three",
      thumbnail: false,
    }, { signal: expect.any(AbortSignal) }),
  );
  expect(call).not.toHaveBeenCalledWith("games.media.image", {
    game_id: "game",
    candidate_id: "four",
    thumbnail: false,
  }, { signal: expect.any(AbortSignal) });
});

test("starting a refresh keeps existing images and controls available without reloading the library", async () => {
  setup();
  await screen.findByRole("button", { name: "one" });
  const original = vi.mocked(call).getMockImplementation()!;
  let finish!: () => void;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.media.refresh")
      await new Promise<void>((resolve) => {
        finish = resolve;
      });
    return original(method, params);
  });
  vi.mocked(call).mockClear();
  const refresh = screen.getByRole("button", { name: "Refresh" });
  fireEvent.click(refresh);
  expect(refresh).toHaveProperty("disabled", true);
  expect(refresh.getAttribute("aria-busy")).toBe("true");
  expect(refresh.querySelector("svg.spin")).toBeTruthy();
  expect(refresh.title).toBe(
    "Rescan local images and update the online gallery",
  );
  for (const name of ["one", "Import image", "Search online"])
    expect(screen.getByRole("button", { name })).toHaveProperty(
      "disabled",
      false,
    );
  for (const button of screen.getAllByRole("button", { name: "Set as cover" }))
    expect(button).toHaveProperty("disabled", false);
  expect(
    screen
      .getByRole("dialog", { name: "Cover and gallery" })
      .querySelector(".loading"),
  ).toBeNull();
  await act(async () => finish());
  await waitFor(() => expect(refresh).toHaveProperty("disabled", false));
  expect(vi.mocked(call).mock.calls.map(([method]) => method)).toEqual([
    "games.media.refresh",
    "games.media.list",
  ]);
});

test("an active background refresh shows progress on the button without adding a loading block", async () => {
  setup((media) => {
    media.running = true;
  });
  await screen.findByRole("button", { name: "one" });
  const refresh = screen.getByRole("button", { name: "Refresh" });
  expect(refresh).toHaveProperty("disabled", true);
  expect(refresh.getAttribute("aria-busy")).toBe("true");
  expect(
    screen
      .getByRole("dialog", { name: "Cover and gallery" })
      .querySelector(".loading"),
  ).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "one" }));
  expect(await screen.findByRole("dialog", { name: "one" })).toBeTruthy();
});

test("automatically selected current cover is disabled while alternatives remain selectable", async () => {
  setup((media) => {
    media.items[0].selected = true;
    media.selected_id = "one";
  });
  const current = await screen.findByRole("button", { name: "Current cover" });
  expect(current).toHaveProperty("disabled", true);
  const alternatives = screen.getAllByRole("button", { name: "Set as cover" });
  expect(alternatives).toHaveLength(3);
  for (const button of alternatives)
    expect(button).toHaveProperty("disabled", false);
  fireEvent.click(current);
  expect(call).not.toHaveBeenCalledWith("games.media.select", {
    game_id: "game",
    candidate_id: "one",
  });
});

test("trash action removes the displayed image using its actual installation and candidate IDs", async () => {
  setup((media) => {
    media.items = [
      {
        ...item("tile"),
        game_id: "older-version",
        candidate_id: "original-id",
        selected: true,
      },
    ];
    media.selected_id = "tile";
    media.manual = true;
  }, "work");
  await screen.findByRole("button", { name: "Current cover" });
  const remove = screen.getByRole("button", { name: "Delete image" });
  expect(remove.querySelector("svg.lucide-trash2")).toBeTruthy();
  fireEvent.click(remove);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.delete", {
      game_id: "older-version",
      candidate_id: "original-id",
    }),
  );
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "tile" })).toBeNull(),
  );
  expect(await screen.findByText("No images yet")).toBeTruthy();
});

test("preview sets the displayed version's image as cover and updates its current-cover state", async () => {
  setup((media) => {
    media.items[1] = {
      ...media.items[1],
      game_id: "older-version",
      candidate_id: "original-two",
    };
  }, "work");
  fireEvent.click(await screen.findByRole("button", { name: "two" }));
  const preview = await screen.findByRole("dialog", { name: "two" });
  fireEvent.click(
    within(preview).getByRole("button", { name: "Set as cover" }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.select", {
      game_id: "older-version",
      candidate_id: "original-two",
    }),
  );
  await waitFor(() =>
    expect(
      within(preview).getByRole("button", { name: "Current cover" }),
    ).toHaveProperty("disabled", true),
  );
  expect(within(preview).getByRole("img")).toBeTruthy();
  fireEvent.keyDown(preview, { key: "ArrowRight" });
  await waitFor(() =>
    expect(
      within(screen.getByRole("dialog", { name: "three" })).getByRole(
        "button",
        { name: "Set as cover" },
      ),
    ).toHaveProperty("disabled", false),
  );
});

test("preview deletion switches to a neighbour and closes after deleting the final image", async () => {
  setup((media) => {
    media.items = media.items.slice(0, 3);
    media.items[1] = {
      ...media.items[1],
      game_id: "older-version",
      candidate_id: "original-two",
    };
  }, "work");
  fireEvent.click(await screen.findByRole("button", { name: "two" }));
  const preview = await screen.findByRole("dialog", { name: "two" });
  const remove = within(preview).getByRole("button", { name: "Delete image" });
  expect(remove.querySelector("svg.lucide-trash2")).toBeTruthy();
  fireEvent.click(remove);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.delete", {
      game_id: "older-version",
      candidate_id: "original-two",
    }),
  );
  for (const label of ["three", "one"]) {
    const next = await screen.findByRole("dialog", { name: label });
    const remove = within(next).getByRole("button", { name: "Delete image" });
    await waitFor(() => expect(remove).toHaveProperty("disabled", false));
    fireEvent.click(remove);
  }
  await waitFor(() =>
    expect(document.querySelector(".image-preview-content")).toBeNull(),
  );
  expect(await screen.findByText("No images yet")).toBeTruthy();
});

test.each(["select", "delete"] as const)(
  "failed preview %s keeps the image visible and shows the error inside the preview",
  async (operation) => {
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "two" }));
    const preview = await screen.findByRole("dialog", { name: "two" });
    await waitFor(() => expect(within(preview).getByRole("img")).toBeTruthy());
    const rpc = vi.mocked(call).getMockImplementation()!;
    vi.mocked(call).mockImplementation(async (method, params) => {
      if (method === `games.media.${operation}`)
        throw new Error("Image change failed");
      return rpc(method, params);
    });
    fireEvent.click(
      within(preview).getByRole("button", {
        name: operation === "select" ? "Set as cover" : "Delete image",
      }),
    );
    await waitFor(() =>
      expect(within(preview).getByRole("alert").textContent).toContain(
        "Image change failed",
      ),
    );
    expect(within(preview).getByRole("img").getAttribute("src")).toContain(
      "two-original.png",
    );
    expect(
      within(preview).getByRole("button", { name: "Set as cover" }),
    ).toHaveProperty("disabled", false);
  },
);

test("searching a title queries both sources concurrently, preserves early results and allows confirming both", async () => {
  setup((media) => {
    media.sources = [
      { provider: "vndb", status: "not_found", error: "", expires_at: 0 },
      { provider: "steam", status: "needs_match", error: "", expires_at: 0 },
    ];
  });
  await screen.findByRole("button", { name: "one" });
  expect(screen.getAllByRole("button", { name: "Search online" })).toHaveLength(
    1,
  );
  await openSearch();
  expect(screen.queryByRole("combobox")).toBeNull();
  vi.mocked(call).mockClear();
  const original = vi.mocked(call).getMockImplementation()!;
  const finish: Record<string, () => void> = {};
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (method === "games.media.search")
      await new Promise<void>((resolve) => {
        finish[params.provider] = resolve;
      });
    return original(method, params);
  });
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "  Astreon  " },
  });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await waitFor(() => expect(Object.keys(finish)).toEqual(["vndb", "steam"]));
  for (const provider of ["vndb", "steam"])
    expect(call).toHaveBeenCalledWith("games.media.search", {
      game_id: "game",
      provider,
      query: "Astreon",
    });
  expect(screen.getByRole("button", { name: "Import image" })).toHaveProperty(
    "disabled",
    false,
  );
  await act(async () => finish.steam());
  const steam = within(screen.getByRole("region", { name: "Steam" }));
  const vndb = within(screen.getByRole("region", { name: "VNDB" }));
  expect(steam.getByText("Astreon")).toBeTruthy();
  expect(vndb.getByRole("status").textContent).toBe("Searching…");
  expect(call).not.toHaveBeenCalledWith("games.media.bind", expect.anything());
  fireEvent.click(steam.getByRole("button", { name: "Confirm binding" }));
  await waitFor(() =>
    expect(steam.getByRole("button", { name: "Bound" })).toHaveProperty(
      "disabled",
      true,
    ),
  );
  await act(async () => finish.vndb());
  fireEvent.click(vndb.getByRole("button", { name: "Confirm binding" }));
  await waitFor(() =>
    expect(vndb.getByRole("button", { name: "Bound" })).toHaveProperty(
      "disabled",
      true,
    ),
  );
  expect(call).toHaveBeenCalledWith("games.media.bind", {
    game_id: "game",
    provider: "steam",
    external_id: "12345",
  });
  expect(call).toHaveBeenCalledWith("games.media.bind", {
    game_id: "game",
    provider: "vndb",
    external_id: "v52777",
  });
  expect(screen.getByRole("textbox")).toHaveProperty("value", "  Astreon  ");
  expect(call).not.toHaveBeenCalledWith(
    "games.media.refresh",
    expect.anything(),
  );
});

test("one failed source preserves the other source's matches; only failed fetches have a retry action", async () => {
  setup((media) => {
    media.sources = [
      {
        provider: "vndb",
        status: "error",
        error: "Fetch failed",
        expires_at: 0,
      },
      { provider: "steam", status: "not_found", error: "", expires_at: 0 },
    ];
  });
  await openSearch();
  const original = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (method === "games.media.search" && params.provider === "vndb")
      throw new Error("VNDB offline");
    return original(method, params);
  });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "VNDB" })).getByRole("alert")
        .textContent,
    ).toContain("VNDB offline"),
  );
  expect(
    within(screen.getByRole("region", { name: "Steam" })).getByRole("button", {
      name: "Confirm binding",
    }),
  ).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Search online" })).toHaveLength(
    1,
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.refresh", {
      game_id: "game",
      provider: "vndb",
    }),
  );
});

test("results from an earlier search cannot replace a changed search term", async () => {
  setup();
  await openSearch();
  const original = vi.mocked(call).getMockImplementation()!;
  const finish: Array<() => void> = [];
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (method === "games.media.search" && params.query === "Old title") {
      await new Promise<void>((resolve) => {
        finish.push(resolve);
      });
      return {
        matches: [
          {
            provider: params.provider,
            external_id: "old",
            title: "Old result",
            developers: [],
          },
        ],
      } as never;
    }
    return original(method, params);
  });
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "Old title" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await waitFor(() => expect(finish).toHaveLength(2));
  fireEvent.change(input, { target: { value: "Astreon" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await waitFor(() =>
    expect(
      screen.getAllByRole("button", { name: "Confirm binding" }),
    ).toHaveLength(2),
  );
  await act(async () => finish.forEach((resolve) => resolve()));
  expect(screen.queryByText("Old result")).toBeNull();
  expect(
    screen.getAllByRole("button", { name: "Confirm binding" }),
  ).toHaveLength(2);
});

test("Steam links search Steam directly without asking the user to choose a source", async () => {
  setup();
  await openSearch();
  const query = "https://store.steampowered.com/app/12345/Astreon/";
  fireEvent.change(screen.getByRole("textbox"), { target: { value: query } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await screen.findByRole("button", { name: "Confirm binding" });
  expect(
    vi
      .mocked(call)
      .mock.calls.filter(([method]) => method === "games.media.search"),
  ).toEqual([
    ["games.media.search", { game_id: "game", provider: "steam", query }],
  ]);
});

test("entry links require explicit confirmation; selecting pins and restore unpins", async () => {
  setup();
  await screen.findByRole("button", { name: "one" });
  await openSearch();
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "https://vndb.org/v52777" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  const bind = await screen.findByRole("button", { name: "Confirm binding" });
  expect(
    vi
      .mocked(call)
      .mock.calls.some(([method]) => method === "games.media.bind"),
  ).toBe(false);
  fireEvent.click(bind);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.bind", {
      game_id: "game",
      provider: "vndb",
      external_id: "v52777",
    }),
  );
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Bound" })).toHaveProperty(
      "disabled",
      true,
    ),
  );
  expect(screen.getByRole("textbox")).toBeTruthy();
  expect(
    vi
      .mocked(call)
      .mock.calls.filter(([method]) => method === "games.media.search"),
  ).toEqual([
    [
      "games.media.search",
      { game_id: "game", provider: "vndb", query: "https://vndb.org/v52777" },
    ],
  ]);
  fireEvent.click(screen.getAllByRole("button", { name: "Set as cover" })[0]);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.select", {
      game_id: "game",
      candidate_id: "one",
    }),
  );
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: "Restore automatic selection" }),
    ).toHaveProperty("disabled", false),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Restore automatic selection" }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.set_cover", {
      game_id: "game",
      path: "",
    }),
  );
  vi.mocked(native.chooseFile).mockResolvedValueOnce("C:/images/custom.png");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Import image" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Import image" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.set_cover", {
      game_id: "game",
      path: "C:/images/custom.png",
    }),
  );
});
