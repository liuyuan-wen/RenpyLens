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
import Library, { type LibraryDropHandler } from "./Library";
import { call, native } from "../api";
import { SettingsProvider } from "../state";
import messages from "../../../assets/locales/zh_CN.json";
import type { LibraryAddResult, LibraryScan } from "../domain";
import type { GameDetails, LibraryWork } from "../../../packages/protocol";

vi.mock("../api", () => ({
  call: vi.fn(),
  native: {
    chooseFile: vi.fn(),
    window: vi.fn(),
    imageUrl: (path: string) => `http://rl-media.localhost/${path}`,
  },
}));
let observers: IntersectionObserverCallback[];
let coverSize = { width: 112, height: 84 };
beforeEach(() => {
  observers = [];
  coverSize = { width: 112, height: 84 };
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    () => ({
      ...coverSize,
      x: 0,
      y: 0,
      top: 0,
      left: 0,
      bottom: coverSize.height,
      right: coverSize.width,
      toJSON() {},
    }),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("ResizeObserverEntry", class {});
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ addEventListener() {}, removeEventListener() {} })),
  );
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
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  vi.resetAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const game = (id: string): LibraryWork => ({
  work_id: id,
  version_count: 1,
  favorite: false,
  total_seconds: 0,
  cover_game_id: id,
  default_game_id: "",
  game_id: id,
  title: id,
  game_version: "",
  engine: "renpy",
  engine_version: "",
  exe_path: `/games/${id}/Game.exe`,
  directory: `/games/${id}`,
  added_at: 100,
  last_launched_at: 0,
  available: true,
  cover_version: "",
  custom_cover: false,
});
function setup(importResult?: LibraryAddResult, rows = [game("first")], initialGameId?: string) {
  const scanState: LibraryScan = {
    id: "scan-1",
    state: "completed",
    progress: 12,
    message: "E:/games",
    games: ["second", "third"].map((id) => ({
      game_id: id,
      title: id,
      engine: "renpy",
      engine_version: "8.3",
      path: `${id}.exe`,
      already_added: false,
    })),
    errors: [],
  };
  const state = {
    game: { cache_id: "active" },
    game_running: false,
    locale: "zh_CN",
    messages,
    settings: {},
    capabilities: { platform: "windows" },
  };
  let drop: LibraryDropHandler | null = null;
  const navigate = vi.fn();
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (method === "state.get") return { ...state } as never;
    if (method === "games.works") return structuredClone(rows) as never;
    if (method === "games.details") {
      const row = rows.find((row) => row.work_id === params.work_id)!;
      const selected = { ...row, version_label: "", removed: false };
      return {
        ...row,
        notes: "",
        cover_candidate_id: "",
        versions: [selected],
        selected,
        metadata: {},
        metadata_sources: {},
        links: [],
        suggestions: [],
        reading: {
          status: "pending",
          read: 0,
          total: 0,
          percent: 0,
          inherited: 0,
          updated_at: 0,
        },
        playtime: {
          total_seconds: 0,
          version_seconds: 0,
          first_at: 0,
          last_at: 0,
          session_count: 0,
          sessions: [],
          days: [],
        },
      } as never;
    }
    if (method === "games.works.media")
      return {
        items: [],
        bindings: [],
        sources: [],
        running: false,
        selected_id: "",
        manual: false,
      } as never;
    if (method === "games.media.refresh") return { running: false } as never;
    if (method === "games.details.update") {
      Object.assign(
        rows.find((row) => row.work_id === params.work_id)!,
        params.fields,
      );
      return { updated: true } as never;
    }
    if (method === "settings.patch") {
      Object.assign(state.settings, params.fields);
      return { values: { ...state.settings } } as never;
    }
    if (method === "games.cover") return { data_url: "" } as never;
    if (method === "games.scan_start" || method === "games.scan_status")
      return structuredClone(scanState) as never;
    if (method === "games.scan_cancel") {
      scanState.state = "cancelled";
      return structuredClone(scanState) as never;
    }
    if (method === "games.add") {
      if (importResult) return importResult as never;
      const added = ["second", "third"].filter((id) =>
        params.paths.includes(`${id}.exe`),
      );
      rows.push(...added.map(game));
      return {
        added,
        errors: params.paths.includes("bad.exe")
          ? [{ path: "bad.exe", message: "Unsupported" }]
          : [],
      } as never;
    }
    if (method === "games.set_cover") rows[0].cover_version = "new-cover";
    if (method === "games.works.delete") {
      if (params.remove_from_library)
        rows.splice(rows.findIndex((row) => row.work_id === params.work_id), 1);
      return { deleted: true } as never;
    }
    if (method === "games.activate") state.game = { cache_id: params.game_id };
    if (method === "games.launch") {
      state.game = { cache_id: params.game_id };
      state.game_running = true;
    }
    return null as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <SettingsProvider>
        <Library
          initialGameId={initialGameId}
          notify={vi.fn()}
          navigate={navigate}
          registerDrop={(handler) => {
            drop = handler;
          }}
        />
      </SettingsProvider>
    </QueryClientProvider>,
  );
  return {
    client,
    rows,
    state,
    scanState,
    navigate,
    drop: (paths: string[]) => drop!(paths),
  };
}

test.each([false, true])("library cleanup keeps entries by default (all: %s)", async (all) => {
  const app = setup(undefined, [game("first"), game("second")]);
  const entry = await screen.findByRole("article", { name: "first" });
  fireEvent.click(all
    ? screen.getByRole("button", { name: messages["library.delete_all"] })
    : within(entry).getByRole("button", { name: messages["workbench.delete_game"] }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByRole("switch", { name: messages["workbench.remove_from_library"] }).getAttribute("aria-checked")).toBe("false");
  expect(within(dialog).getByRole("switch", { name: messages["workbench.delete_characters"] }).getAttribute("aria-checked")).toBe("true");
  expect(within(dialog).queryByText(messages["details.delete_records"])).toBeNull();
  fireEvent.click(within(dialog).getByRole("button", { name: messages["workbench.delete_confirm"] }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  for (const work of app.rows.slice(0, all ? 2 : 1))
    expect(call).toHaveBeenCalledWith("games.works.delete", {
      work_id: work.work_id,
      delete_translations: true,
      delete_manual: false,
      delete_characters: true,
      uninstall_hook: true,
      remove_from_library: false,
    });
  expect(screen.getByRole("article", { name: "first" })).toBeTruthy();
  expect(screen.getByRole("article", { name: "second" })).toBeTruthy();
});

test("pending artwork follows displayed locale order and sorting changes", async () => {
  const rows = [game("z"), game("a"), game("new")];
  rows[0].title = "重庆";
  rows[1].title = "北京";
  rows[2].title = "Alpha";
  rows[2].added_at = 200;
  setup(undefined, rows);
  const orderedIds = () => screen.getAllByRole("article")
    .map((entry) => rows.find((row) => entry.getAttribute("aria-label") === row.title)!.game_id);
  await screen.findByRole("article", { name: "Alpha" });
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.media.reorder", {
    game_ids: orderedIds(),
  }));
  vi.mocked(call).mockClear();
  fireEvent.click(screen.getByRole("combobox", { name: "排序" }));
  const option = screen.getByRole("option", { name: "名称" });
  fireEvent.pointerDown(option, { pointerType: "touch" });
  fireEvent.click(option);
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.media.reorder", {
    game_ids: orderedIds(),
  }));
});

test("library cleanup removes an entry only after explicitly enabling removal", async () => {
  setup();
  const entry = await screen.findByRole("article", { name: "first" });
  fireEvent.click(within(entry).getByRole("button", { name: messages["workbench.delete_game"] }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("switch", { name: messages["workbench.remove_from_library"] }));
  fireEvent.click(within(dialog).getByRole("switch", { name: messages["workbench.delete_characters"] }));
  expect(within(dialog).getByText(messages["details.delete_records"])).toBeTruthy();
  fireEvent.click(within(dialog).getByRole("button", { name: messages["workbench.delete_confirm"] }));
  await waitFor(() => expect(screen.queryByRole("article", { name: "first" })).toBeNull());
  expect(call).toHaveBeenCalledWith("games.works.delete", {
    work_id: "first",
    delete_translations: true,
    delete_manual: false,
    delete_characters: false,
    uninstall_hook: true,
    remove_from_library: true,
  });
});

test("grid is the default and switching layouts persists without changing the game or filter", async () => {
  const app = setup();
  const entry = await screen.findByRole("article", { name: "first" });
  expect(entry.parentElement?.dataset.layout).toBe("grid");
  expect(within(entry).queryByText(app.rows[0].exe_path)).toBeNull();
  expect(
    screen
      .getByRole("button", { name: "网格视图" })
      .getAttribute("aria-pressed"),
  ).toBe("true");
  fireEvent.change(screen.getByRole("textbox", { name: "搜索游戏" }), {
    target: { value: "first" },
  });
  fireEvent.click(screen.getByRole("button", { name: "列表视图" }));
  await waitFor(() =>
    expect(app.state.settings).toEqual({ library_layout: "list" }),
  );
  expect(entry.parentElement?.dataset.layout).toBe("list");
  expect(within(entry).queryByText(app.rows[0].exe_path)).toBeNull();
  expect(screen.getByRole("article", { name: "first" })).toBe(entry);
  expect(screen.getByRole("textbox", { name: "搜索游戏" })).toHaveProperty(
    "value",
    "first",
  );
  expect(app.state.game.cache_id).toBe("active");
  fireEvent.click(screen.getByRole("button", { name: "网格视图" }));
  await waitFor(() =>
    expect(app.state.settings).toEqual({ library_layout: "grid" }),
  );
  expect(entry.parentElement?.dataset.layout).toBe("grid");
});

test("work cards show the engine beside the name and omit installation versions in both layouts", async () => {
  setup(undefined, [
    { ...game("first"), game_version: "0.9.5", version_count: 2 },
    { ...game("episode"), game_version: "Episode14" },
    game("unknown"),
  ]);
  const entry = await screen.findByRole("article", { name: "first" });
  for (const [label, layout] of [
    ["列表视图", "list"],
    ["网格视图", "grid"],
  ]) {
    fireEvent.click(screen.getByRole("button", { name: label }));
    await waitFor(() =>
      expect(entry.parentElement?.dataset.layout).toBe(layout),
    );
    expect(screen.getAllByRole("article")).toHaveLength(3);
    const title = within(entry).getByText("first", { selector: ".library-title" });
    expect(title.nextElementSibling).toBe(within(entry).getByText("Ren’Py"));
    expect(screen.queryByText(/0\.9\.5|Episode14/)).toBeNull();
  }
});

test("card favorites are shared by work and favorites-only follows changes in both layouts", async () => {
  const app = setup(undefined, [
    { ...game("first"), work_id: "shared-work", version_count: 2 },
    game("second"),
  ]);
  app.state.game_running = true;
  const entry = await screen.findByRole("article", { name: "first" });
  fireEvent.click(within(entry).getByRole("button", { name: "收藏" }));
  await waitFor(() =>
    expect(
      within(entry)
        .getByRole("button", { name: "取消收藏" })
        .getAttribute("aria-pressed"),
    ).toBe("true"),
  );
  expect(call).toHaveBeenCalledWith("games.details.update", {
    work_id: "shared-work",
    fields: { favorite: true },
  });
  const filter = screen.getByRole("button", { name: "仅收藏" });
  fireEvent.click(filter);
  expect(screen.queryByRole("article", { name: "second" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "网格视图" }));
  await waitFor(() => expect(entry.parentElement?.dataset.layout).toBe("grid"));
  fireEvent.click(within(entry).getByRole("button", { name: "取消收藏" }));
  await waitFor(() => expect(screen.queryByRole("article")).toBeNull());
  expect(app.rows[0].favorite).toBe(false);
  fireEvent.click(filter);
  expect(screen.getAllByRole("article")).toHaveLength(2);
  expect(app.state.game.cache_id).toBe("active");
});

test("failed favorite updates keep the previous state and allow another attempt", async () => {
  setup();
  const entry = await screen.findByRole("article", { name: "first" });
  const original = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.details.update")
      throw new Error("Unable to save favorite");
    return original(method, params);
  });
  fireEvent.click(within(entry).getByRole("button", { name: "收藏" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Unable to save favorite",
  );
  await waitFor(() =>
    expect(within(entry).getByRole("button", { name: "收藏" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  expect(
    within(entry)
      .getByRole("button", { name: "收藏" })
      .getAttribute("aria-pressed"),
  ).toBe("false");
  vi.mocked(call).mockImplementation(original);
  fireEvent.click(within(entry).getByRole("button", { name: "收藏" }));
  await within(entry).findByRole("button", { name: "取消收藏" });
});

test("favorite changes are immediate during saving and never reload the library or application", async () => {
  const app = setup(undefined, [game("first"), game("second")]);
  const entry = await screen.findByRole("article", { name: "first" });
  const other = screen.getByRole("article", { name: "second" });
  // Prime an inactive detail view, including a second installation's view.
  const details = await call("games.details", {
    work_id: "first",
  });
  app.client.setQueryData(["game-details", "first", ""], details);
  app.client.setQueryData(["game-details", "first", "other-version"], details);
  const original = vi.mocked(call).getMockImplementation()!;
  let save!: () => Promise<void>;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "games.details.update"
      ? new Promise((resolve) => {
          save = async () => resolve(await original(method, params));
        })
      : original(method, params),
  );
  vi.mocked(call).mockClear();
  fireEvent.click(within(entry).getByRole("button", { name: "收藏" }));
  expect(
    within(entry).getByRole("button", { name: "取消收藏" }),
  ).toHaveProperty("disabled", true);
  expect(within(other).getByRole("button", { name: "收藏" })).toHaveProperty(
    "disabled",
    false,
  );
  expect(
    within(entry).getByRole("button", { name: "启动游戏" }),
  ).toHaveProperty("disabled", false);
  expect(app.rows[0].favorite).toBe(false);
  for (const version of ["", "other-version"])
    expect(
      app.client.getQueryData(["game-details", "first", version]),
    ).toMatchObject({
      favorite: true,
    });
  await waitFor(() => expect(save).toBeTypeOf("function"));
  await act(async () => save());
  await waitFor(() =>
    expect(
      within(entry).getByRole("button", { name: "取消收藏" }),
    ).toHaveProperty("disabled", false),
  );
  fireEvent.click(within(entry).getByRole("button", { name: "取消收藏" }));
  expect(
    within(entry)
      .getByRole("button", { name: "收藏" })
      .getAttribute("aria-pressed"),
  ).toBe("false");
  await waitFor(() => expect(call).toHaveBeenCalledTimes(2));
  await act(async () => save());
  await waitFor(() =>
    expect(within(entry).getByRole("button", { name: "收藏" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  expect(app.rows[0].favorite).toBe(false);
  expect(vi.mocked(call).mock.calls.map(([method]) => method)).toEqual([
    "games.details.update",
    "games.details.update",
  ]);
});

test("file imports report partial results without changing the active game", async () => {
  const app = setup();
  await screen.findByRole("article", { name: "first" });
  vi.mocked(native.chooseFile).mockResolvedValueOnce([
    "second.exe",
    "bad.exe",
  ] as never);
  fireEvent.click(screen.getByRole("button", { name: "添加游戏" }));
  await screen.findByRole("article", { name: "second" });
  expect(native.chooseFile).toHaveBeenCalledWith({
    title: "选择游戏文件",
    directory: false,
    multiple: true,
  });
  expect(call).toHaveBeenCalledWith("games.add", {
    paths: ["second.exe", "bad.exe"],
  });
  expect(screen.getByRole("alert").textContent).toContain(
    "bad.exe: Unsupported",
  );
  expect(app.state.game.cache_id).toBe("active");
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.select"),
  ).toBe(false);
});

test("folder scanning defaults to all selected and imports only checked games after confirmation", async () => {
  const app = setup();
  app.scanState.games.unshift({
    game_id: "first",
    title: "first",
    engine: "renpy",
    engine_version: "8.3",
    path: "first.exe",
    already_added: true,
  });
  await screen.findByRole("article", { name: "first" });
  vi.mocked(native.chooseFile).mockResolvedValueOnce(["E:/games"] as never);
  fireEvent.click(screen.getByRole("button", { name: "扫描游戏文件夹" }));
  const dialog = await screen.findByRole("dialog", { name: "扫描游戏文件夹" });
  expect(native.chooseFile).toHaveBeenCalledWith({
    title: "扫描游戏文件夹",
    directory: true,
    multiple: true,
  });
  expect(call).toHaveBeenCalledWith("games.scan_start", {
    paths: ["E:/games"],
  });
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.add"),
  ).toBe(false);
  expect(
    within(dialog).getByRole("checkbox", { name: "second" }),
  ).toHaveProperty("checked", true);
  const existing = within(dialog).getByRole("checkbox", { name: "first" });
  expect(existing).toHaveProperty("checked", true);
  expect(existing).toHaveProperty("disabled", true);
  fireEvent.click(within(dialog).getByText("first", { exact: true }));
  expect(existing).toHaveProperty("checked", true);
  fireEvent.click(within(dialog).getByRole("button", { name: "全不选" }));
  expect(existing).toHaveProperty("checked", true);
  expect(within(dialog).getByText("已在库中 1 个游戏")).toBeTruthy();
  expect(within(dialog).getByText("已选择 0 / 2 个游戏")).toBeTruthy();
  expect(
    within(dialog).getByRole("checkbox", { name: "second" }),
  ).toHaveProperty("checked", false);
  expect(
    within(dialog).getByRole("button", { name: "确认导入" }),
  ).toHaveProperty("disabled", true);
  fireEvent.click(within(dialog).getByRole("button", { name: "全选" }));
  fireEvent.click(within(dialog).getByRole("checkbox", { name: "second" }));
  fireEvent.click(within(dialog).getByRole("button", { name: "确认导入" }));
  await screen.findByRole("article", { name: "third" });
  expect(call).toHaveBeenCalledWith("games.add", { paths: ["third.exe"] });
  expect(app.rows.map((row) => row.game_id)).toEqual(["first", "third"]);
  expect(app.state.game.cache_id).toBe("active");
});

test("a scan containing only existing games stays checked and cannot be imported again", async () => {
  const app = setup(undefined, [game("second"), game("third")]);
  app.scanState.games.forEach((game) => {
    game.already_added = true;
  });
  await screen.findByRole("article", { name: "second" });
  await act(async () => app.drop(["E:/games"]));
  const dialog = screen.getByRole("dialog", { name: "扫描游戏文件夹" });
  for (const checkbox of within(dialog).getAllByRole("checkbox")) {
    expect(checkbox).toHaveProperty("disabled", true);
    expect(checkbox).toHaveProperty("checked", true);
  }
  expect(within(dialog).getByRole("button", { name: "全选" })).toHaveProperty(
    "disabled",
    true,
  );
  const confirm = within(dialog).getByRole("button", { name: "确认导入" });
  expect(confirm).toHaveProperty("disabled", true);
  fireEvent.click(confirm);
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.add"),
  ).toBe(false);
});

test("a folder with no games shows the scan result instead of an already-added notice", async () => {
  const app = setup();
  app.scanState.games = [];
  await screen.findByRole("article", { name: "first" });
  await act(async () => app.drop(["E:/empty"]));
  expect(screen.getByText(messages["library.no_games_found"])).toBeTruthy();
  expect(screen.getByRole("button", { name: "确认导入" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(screen.queryByText("所选游戏已在游戏库中")).toBeNull();
});

test("confirming a large scan imports all selected games within the request limit", async () => {
  const app = setup({ added: [], errors: [] });
  app.scanState.games = Array.from({ length: 130 }, (_, index) => ({
    game_id: `game-${index}`,
    title: `Game ${index}`,
    engine: "renpy",
    engine_version: "8.3",
    path: `E:/games/${index}/Game.exe`,
    already_added: false,
  }));
  await screen.findByRole("article", { name: "first" });
  await act(async () => app.drop(["E:/games"]));
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.add"),
  ).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "确认导入" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  const batches = vi
    .mocked(call)
    .mock.calls.filter(([method]) => method === "games.add")
    .map(([, params]) => (params as { paths: string[] }).paths);
  expect(batches.map((paths) => paths.length)).toEqual([128, 2]);
  expect(batches.flat()).toEqual(app.scanState.games.map((game) => game.path));
});

test("adding an existing game shows an existing-game notice instead of a success count", async () => {
  const app = setup({ added: [], errors: [] });
  await screen.findByRole("article", { name: "first" });
  vi.mocked(native.chooseFile).mockResolvedValueOnce("/games/first/Game.exe");
  fireEvent.click(screen.getByRole("button", { name: "添加游戏" }));
  await screen.findByText("所选游戏已在游戏库中");
  expect(screen.queryByText("已添加 1 个游戏")).toBeNull();
  expect(screen.getAllByRole("article")).toHaveLength(1);
  expect(app.state.game.cache_id).toBe("active");
  fireEvent.click(
    within(screen.getByRole("status")).getByRole("button", { name: "关闭" }),
  );
  expect(screen.queryByText("所选游戏已在游戏库中")).toBeNull();
  expect(screen.getAllByRole("article")).toHaveLength(1);
});

test("native drops use the library importer and cover requests wait for visibility", async () => {
  const app = setup();
  await screen.findByRole("article", { name: "first" });
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.cover"),
  ).toBe(false);
  await act(async () =>
    observers[0](
      [{ isIntersecting: true } as IntersectionObserverEntry],
      {} as IntersectionObserver,
    ),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.cover", {
      game_id: "first",
      width: 112,
      height: 84,
    }),
  );
  await act(async () => app.drop(["/games/new-folder"]));
  expect(call).toHaveBeenCalledWith("games.scan_start", {
    paths: ["/games/new-folder"],
  });
  expect(app.state.game.cache_id).toBe("active");
});

test("covers follow physical display size and load the full image only for preview", async () => {
  setup();
  await screen.findByRole("article", { name: "first" });
  const original = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params: any) =>
    method === "games.cover"
      ? ({
          data_url: params.width
            ? "data:image/png;base64,thumbnail"
            : "data:image/jpeg;base64,original",
        } as never)
      : method === "games.media.image"
        ? ({
            path: "original.png",
            width: 2560,
            height: 1440,
            original_available: true,
          } as never)
        : original(method, params),
  );
  await act(async () =>
    observers[0](
      [{ isIntersecting: true } as IntersectionObserverEntry],
      {} as IntersectionObserver,
    ),
  );
  const cover = await screen.findByRole("img", { name: "first" });
  expect(cover.getAttribute("src")).toBe("data:image/png;base64,thumbnail");
  for (const scale of [1, 1.25, 1.5, 2]) {
    vi.stubGlobal("devicePixelRatio", scale);
    fireEvent(window, new Event("resize"));
    await waitFor(() =>
      expect(call).toHaveBeenCalledWith("games.cover", {
        game_id: "first",
        width: 112 * scale,
        height: 84 * scale,
      }),
    );
  }
  expect(call).not.toHaveBeenCalledWith("games.cover", { game_id: "first" });
  fireEvent.click(screen.getByRole("button", { name: "查看封面" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.media.image", {
      game_id: "first",
    }),
  );
  await waitFor(() =>
    expect(
      document.querySelector(".image-preview-content img")?.getAttribute("src"),
    ).toBe("http://rl-media.localhost/original.png"),
  );
});

test("scan progress and discoveries update live; cancelling imports nothing", async () => {
  const app = setup();
  app.scanState.state = "running";
  app.scanState.games = [app.scanState.games[0]];
  await screen.findByRole("article", { name: "first" });
  await act(async () => app.drop(["E:/games"]));
  const dialog = screen.getByRole("dialog");
  expect(
    within(dialog).getByRole("button", { name: "确认导入" }),
  ).toHaveProperty("disabled", true);
  expect(
    within(dialog).getByRole("checkbox", { name: "second" }),
  ).toHaveProperty("disabled", true);
  expect(within(dialog).getByText("已检查 12 个文件夹")).toBeTruthy();
  app.scanState.progress = 24;
  app.scanState.message = "E:/games/Nested";
  await within(dialog).findByText("已检查 24 个文件夹");
  fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(call).toHaveBeenCalledWith("games.scan_cancel", { scan_id: "scan-1" });
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.add"),
  ).toBe(false);
  expect(app.rows).toHaveLength(1);
});

test("newly discovered games are selected when a running scan completes", async () => {
  const app = setup();
  const last = app.scanState.games.pop()!;
  app.scanState.state = "running";
  await screen.findByRole("article", { name: "first" });
  await act(async () => app.drop(["E:/games"]));
  app.scanState.games.push(last);
  app.scanState.state = "completed";
  const checkbox = await screen.findByRole("checkbox", { name: "third" });
  await waitFor(() => expect(checkbox).toHaveProperty("checked", true));
  expect(screen.getByRole("button", { name: "确认导入" })).toHaveProperty(
    "disabled",
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.add"),
  ).toBe(false);
});

test.each(["grid", "list"])("%s card menu opens the game's workbench while another game runs", async (layout) => {
  const row = { ...game("installation"), work_id: "work", cover_game_id: "cover-owner", available: false };
  const app = setup(undefined, [row]);
  app.state.game_running = true;
  const card = await screen.findByRole("article", { name: "installation" });
  if (layout === "list") fireEvent.click(screen.getByRole("button", { name: "列表视图" }));
  fireEvent.keyDown(within(card).getByRole("button", { name: "更多操作" }), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("menuitem", { name: "打开工作台" }));
  await waitFor(() => expect(native.window).toHaveBeenCalledWith("open_game_workbench", {
    game_id: "installation", tab: "characters",
  }));
  expect(app.state.game.cache_id).toBe("active");
  expect(call).not.toHaveBeenCalledWith("games.activate", expect.anything());
  expect(call).not.toHaveBeenCalledWith("games.launch", expect.anything());
  expect(screen.queryByRole("menu")).toBeNull();
});

test("launch actions keep using the installation identity", async () => {
  setup();
  const card = await screen.findByRole("article", { name: "first" });
  await act(async () =>
    observers[0](
      [{ isIntersecting: true } as IntersectionObserverEntry],
      {} as IntersectionObserver,
    ),
  );
  await waitFor(() =>
    expect(
      within(card).getByRole("button", { name: "启动游戏" }),
    ).toHaveProperty("disabled", false),
  );
  fireEvent.click(within(card).getByRole("button", { name: "启动游戏" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.launch", { game_id: "first" }),
  );
  await screen.findByRole("button", { name: "接入游戏" });
  expect(screen.getByRole("button", { name: "接入游戏" })).toHaveProperty(
    "disabled",
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "接入游戏" }));
  await waitFor(() =>
    expect(
      vi
        .mocked(call)
        .mock.calls.filter(([method]) => method === "games.launch"),
    ).toHaveLength(2),
  );
});

test("details replace the standalone gallery entry and returning preserves filters and active game", async () => {
  const app = setup(undefined, [game("first"), game("second")]);
  const first = await screen.findByRole("article", { name: "first" });
  fireEvent.change(screen.getByRole("textbox", { name: "搜索游戏" }), {
    target: { value: "first" },
  });
  fireEvent.click(within(first).getByRole("button", { name: "详细信息" }));
  await screen.findByRole("tab", { name: "概览" });
  expect(call).not.toHaveBeenCalledWith("games.activate", expect.anything());
  expect(app.state.game.cache_id).toBe("active");
  fireEvent.click(screen.getByRole("button", { name: "返回游戏库" }));
  await screen.findByRole("article", { name: "first" });
  expect(screen.getByRole("textbox", { name: "搜索游戏" })).toHaveProperty(
    "value",
    "first",
  );
  expect(screen.queryByRole("article", { name: "second" })).toBeNull();
});

test("cover import belongs to the gallery inside details", async () => {
  setup();
  const card = await screen.findByRole("article", { name: "first" });
  fireEvent.click(within(card).getByRole("button", { name: "详细信息" }));
  fireEvent.click(await screen.findByRole("tab", { name: "图库" }));
  vi.mocked(native.chooseFile).mockResolvedValueOnce("/images/cover.png");
  fireEvent.click(screen.getByRole("button", { name: "导入图片" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.set_cover", {
      game_id: "first",
      path: "/images/cover.png",
    }),
  );
  expect(screen.queryByRole("dialog", { name: "封面与图库" })).toBeNull();
});


test("Home navigation opens the requested installation of a merged work and returning stays in the library", async () => {
  const work = { ...game("first"), game_ids: ["first", "alternate"] };
  const app = setup(undefined, [work], "alternate");
  await screen.findByRole("tab", { name: "概览" });
  expect(call).toHaveBeenCalledWith("games.details", { work_id: "first", game_id: "alternate", refresh_content: true }, { signal: expect.any(AbortSignal) });
  expect(app.state.game.cache_id).toBe("active");
  expect(call).not.toHaveBeenCalledWith("games.activate", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "返回游戏库" }));
  await screen.findByRole("article", { name: "first" });
  await act(async () => { await app.client.invalidateQueries({ queryKey: ["library"] }); });
  expect(screen.queryByRole("tab", { name: "概览" })).toBeNull();
});
