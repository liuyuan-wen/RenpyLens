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
import GameDetailsPage from "./GameDetails";
import type { GameDetails, LibraryVersion } from "../../../packages/protocol";
import { call, native } from "../api";
import messages from "../../../assets/locales/zh_CN.json";

vi.mock("../api", () => ({
  call: vi.fn(),
  native: {
    chooseFile: vi.fn(),
    window: vi.fn(),
    open: vi.fn(),
    imageUrl: (path: string) => path,
  },
}));
const application = {
  settings:{target_lang:'English'},
  game: { cache_id: "running-game" },
  game_running: false,
  locale: "zh_CN",
};
vi.mock("../state", () => ({
  useApplication: () => ({ data: application }),
  useSettings: () => ({ drafts: {}, patch: vi.fn(), flush: async () => true }),
  useText: () => (key: string, params?: Record<string, unknown>) => {
    let text = (messages as Record<string, string>)[key] || key;
    for (const [name, value] of Object.entries(params || {}))
      text = text.replace(`{${name}}`, String(value));
    return text;
  },
}));
let client: QueryClient;
beforeEach(() => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("matchMedia", () => ({
    addEventListener() {},
    removeEventListener() {},
  }));
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  application.game_running = false;
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
});
afterEach(() => {
  cleanup();
  client.clear();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

function version(id: string): LibraryVersion {
  return {
    game_id: id,
    title: "Example",
    engine: "renpy",
    engine_version: "8.4",
    game_version: id === "v1" ? "1.0" : "2.0",
    version_label: "",
    exe_path: `/games/${id}/Game.exe`,
    directory: `/games/${id}`,
    available: true,
    removed: false,
    added_at: 100,
    last_launched_at: 0,
    cover_version: "",
    custom_cover: false,
  };
}
function setHistory(data: GameDetails, count: number) {
  const session = data.playtime.sessions[0];
  data.playtime.session_count = count;
  data.playtime.sessions = Array.from({ length: count }, (_, index) => ({
    ...session,
    id: `session-${index}`,
    started_at: session.started_at - index * 3600,
    version: `history-${index + 1}`,
  }));
}
function setup(change?: (data: GameDetails) => void, showCover = false) {
  const v1 = version("v1"),
    v2 = version("v2");
  const data: GameDetails = {
    work_id: "work",
    title: "Example",
    favorite: false,
    notes: "Saved note",
    default_game_id: "",
    automatic_game_id: "v1",
    cover_game_id: "v1",
    cover_candidate_id: "",
    versions: [v1, v2],
    selected: v1,
    metadata: { description: "Game description", developers: ["Studio"] },
    metadata_sources: { developers: "vndb" },
    links: [],
    suggestions: [],
    playtime: {
      total_seconds: 7200,
      version_seconds: 3600,
      first_at: 1700000000,
      last_at: 1700007200,
      session_count: 1,
      sessions: [
        {
          id: "s",
          game_id: "v1",
          started_at: 1700000000,
          last_at: 1700007200,
          seconds: 7200,
          ended: 1,
          version: "1.0",
          removed: false,
        },
      ],
      days: [{ day: "2026-10-24", seconds: 7200 }],
    },
    reading: {
      status: "ready",
      read: 25,
      total: 100,
      percent: 25,
      inherited: 5,
      updated_at: 1700000000,
    },
  };
  change?.(data);
  const onClose = vi.fn(),
    notify = vi.fn(),
    navigate = vi.fn();
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (method === "games.details")
      return {
        ...structuredClone(data),
        playtime: {
          ...structuredClone(data.playtime),
          sessions: structuredClone(data.playtime.sessions.slice(0, 20)),
        },
        selected: data.versions.find(
          (v) =>
            v.game_id ===
            (params.game_id || data.default_game_id || data.automatic_game_id),
        ),
      } as never;
    if (method === "games.details.update") {
      Object.assign(data, params.fields);
      return { updated: true } as never;
    }
    if (method === "games.versions.update") {
      data.versions.find((v) => v.game_id === params.game_id)!.version_label =
        params.label;
      return { updated: true } as never;
    }
    if (method === "games.versions.unlink") {
      data.versions = data.versions.filter((v) => v.game_id !== params.game_id);
      data.selected = data.versions[0];
      return { work_id: "separated" } as never;
    }
    if (method === "games.cover")
      return {
        data_url: showCover ? "data:image/png;base64,AA==" : "",
      } as never;
    if (method === "games.media.image")
      return {
        path: `/original/${params.game_id}.png`,
        width: 2560,
        height: 1440,
        original_available: true,
      } as never;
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
    if (method === "games.playtime")
      return {
        ...data.playtime,
        sessions: data.playtime.sessions.slice(
          params.offset,
          params.offset + params.limit,
        ),
      } as never;
    return {} as never;
  });
  render(
    <QueryClientProvider client={client}>
      <GameDetailsPage
        workId="work"
        onClose={onClose}
        notify={notify}
        navigate={navigate}
      />
    </QueryClientProvider>,
  );
  return { data, onClose, notify, navigate };
}

test("editing the work title updates every cached version and library card without blocking other controls", async () => {
  const { data } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "编辑名称" }));
  client.setQueryData(["game-details", "work", "v2"], {
    ...structuredClone(data),
    selected: structuredClone(data.versions[1]),
  });
  client.setQueryData(
    ["library", "works"],
    [
      { work_id: "work", title: "Example" },
      { work_id: "other", title: "Other game" },
    ],
  );
  const original = vi.mocked(call).getMockImplementation()!;
  let finish!: () => void;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.details.update")
      await new Promise<void>((resolve) => {
        finish = resolve;
      });
    return original(method, params);
  });
  vi.mocked(call).mockClear();
  const input = screen.getByRole("textbox", { name: "游戏名称" });
  fireEvent.change(input, { target: { value: "  New name  " } });
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  expect(input).toHaveProperty("disabled", true);
  for (const name of ["启动游戏", "进入主页", "工作台", "收藏"])
    expect(screen.getByRole("button", { name })).toHaveProperty(
      "disabled",
      false,
    );
  expect(screen.getByRole("combobox", { name: "版本选择" })).toHaveProperty(
    "disabled",
    false,
  );
  await act(async () => finish());
  await screen.findByRole("heading", { name: "New name" });
  expect(data.title).toBe("New name");
  const cached = client.getQueryData<GameDetails>([
    "game-details",
    "work",
    "v2",
  ]);
  expect(cached?.title).toBe("New name");
  expect(cached?.selected.title).toBe("New name");
  expect(cached?.versions.map((v) => v.title)).toEqual([
    "New name",
    "New name",
  ]);
  expect(client.getQueryData(["library", "works"])).toEqual([
    { work_id: "work", title: "New name" },
    { work_id: "other", title: "Other game" },
  ]);
  expect(vi.mocked(call).mock.calls).toEqual([
    [
      "games.details.update",
      { work_id: "work", fields: { title: "New name" } },
    ],
  ]);
});

test("blank, unchanged, cancelled and composing title edits never rename the game", async () => {
  const { data } = setup();
  const edit = await screen.findByRole("button", { name: "编辑名称" });
  vi.mocked(call).mockClear();
  fireEvent.click(edit);
  const input = screen.getByRole("textbox", { name: "游戏名称" });
  const header = within(input.closest("header")!);
  fireEvent.change(input, { target: { value: "   " } });
  expect(header.getByRole("button", { name: "保存" })).toHaveProperty(
    "disabled",
    true,
  );
  fireEvent.keyDown(input, { key: "Enter" });
  fireEvent.change(input, { target: { value: "Draft" } });
  fireEvent.keyDown(input, { key: "Enter", isComposing: true });
  fireEvent.keyDown(input, { key: "Escape" });
  expect(screen.getByRole("heading", { name: "Example" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "编辑名称" }));
  fireEvent.change(screen.getByRole("textbox", { name: "游戏名称" }), {
    target: { value: " Example " },
  });
  fireEvent.click(header.getByRole("button", { name: "保存" }));
  expect(screen.queryByRole("textbox", { name: "游戏名称" })).toBeNull();
  expect(data.title).toBe("Example");
  expect(call).not.toHaveBeenCalled();
});

test("a failed name save preserves the draft and allows retry", async () => {
  const { data, notify } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "编辑名称" }));
  const original = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.details.update") throw new Error("Name save failed");
    return original(method, params);
  });
  const input = screen.getByRole("textbox", { name: "游戏名称" });
  const header = within(input.closest("header")!);
  fireEvent.change(input, { target: { value: "Retry name" } });
  fireEvent.click(header.getByRole("button", { name: "保存" }));
  await waitFor(() =>
    expect(notify).toHaveBeenCalledWith("Error: Name save failed"),
  );
  expect(input).toHaveProperty("value", "Retry name");
  expect(input).toHaveProperty("disabled", false);
  expect(data.title).toBe("Example");
  vi.mocked(call).mockImplementation(original);
  fireEvent.click(header.getByRole("button", { name: "保存" }));
  await screen.findByRole("heading", { name: "Retry name" });
  expect(screen.queryByRole("alert")).toBeNull();
});

test("detail cover opens the shared preview and loads the cover owner's original on demand", async () => {
  setup((data) => {
    data.cover_game_id = "v2";
  }, true);
  const cover = await screen.findByRole("button", {
    name: messages["library.preview_cover"],
  });
  expect(
    vi
      .mocked(call)
      .mock.calls.some(([method]) => method === "games.media.image"),
  ).toBe(false);
  fireEvent.click(cover);
  const preview = await screen.findByRole("dialog", { name: "Example" });
  await waitFor(() =>
    expect(within(preview).getByRole("img").getAttribute("src")).toBe(
      "/original/v2.png",
    ),
  );
  expect(call).toHaveBeenCalledWith("games.media.image", { game_id: "v2" }, { signal: expect.any(AbortSignal) });
  fireEvent.keyDown(preview, { key: "Escape" });
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "Example" })).toBeNull(),
  );
});

test("version browsing is read-only; explicit launch and workbench use selected installation", async () => {
  setup((data) => {
    data.versions[1].added_at = 200;
  });
  await screen.findByRole("tab", { name: "概览" });
  const importedAt = () =>
    within(screen.getByRole("tabpanel", { name: "概览" })).getByText("导入时间")
      .nextElementSibling;
  expect(importedAt()?.textContent).toBe(
    new Date(100 * 1000).toLocaleString("zh-CN"),
  );
  expect(
    within(screen.getByRole("tabpanel", { name: "概览" })).getByText(
      "/games/v1/Game.exe",
    ),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("combobox", { name: "版本选择" }));
  const option = await screen.findByRole("option", { name: "2.0" });
  fireEvent.pointerDown(option, { pointerType: "touch" });
  fireEvent.click(option);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.details", {
      work_id: "work",
      game_id: "v2",
      refresh_content: true,
    }, { signal: expect.any(AbortSignal) }),
  );
  await waitFor(() =>
    expect(
      within(screen.getByRole("tabpanel", { name: "概览" })).getByText(
        "/games/v2/Game.exe",
      ),
    ).toBeTruthy(),
  );
  expect(
    within(screen.getByRole("tabpanel", { name: "概览" })).queryByText(
      "/games/v1/Game.exe",
    ),
  ).toBeNull();
  expect(importedAt()?.textContent).toBe(
    new Date(200 * 1000).toLocaleString("zh-CN"),
  );
  expect(
    vi
      .mocked(call)
      .mock.calls.some(([method]) =>
        ["games.activate", "games.launch", "texts.scope"].includes(method),
      ),
  ).toBe(false);
  fireEvent.click(await screen.findByRole("button", { name: "启动游戏" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.launch", { game_id: "v2" }),
  );
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "工作台" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "工作台" }));
  await waitFor(() =>
    expect(native.window).toHaveBeenCalledWith("open_game_workbench", {
      game_id: "v2",
      tab: "characters",
    }),
  );
});

test("unavailable explicit default requires selection rather than launching another version", async () => {
  setup((data) => {
    data.default_game_id = "v1";
    data.versions[0].available = false;
  });
  await screen.findByRole("tab", { name: "概览" });
  expect(screen.getByRole("button", { name: "启动游戏" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(call).not.toHaveBeenCalledWith("games.launch", expect.anything());
});

test("identical version numbers remain distinguishable by installation directory", async () => {
  setup((data) => {
    data.versions[1].game_version = "1.0";
  });
  fireEvent.click(await screen.findByRole("combobox", { name: "版本选择" }));
  expect(screen.getByRole("option", { name: "1.0 · /games/v1" })).toBeTruthy();
  const option = screen.getByRole("option", { name: "1.0 · /games/v2" });
  fireEvent.pointerDown(option, { pointerType: "touch" });
  fireEvent.click(option);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.details", {
      work_id: "work",
      game_id: "v2",
      refresh_content: true,
    }, { signal: expect.any(AbortSignal) }),
  );
});

test("unlinking the displayed installation returns to a remaining version", async () => {
  setup();
  fireEvent.click(await screen.findByRole("combobox", { name: "版本选择" }));
  const option = await screen.findByRole("option", { name: "2.0" });
  fireEvent.pointerDown(option, { pointerType: "touch" });
  fireEvent.click(option);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.details", {
      work_id: "work",
      game_id: "v2",
      refresh_content: true,
    }, { signal: expect.any(AbortSignal) }),
  );
  fireEvent.click(await screen.findByRole("tab", { name: "版本" }));
  fireEvent.click(screen.getAllByRole("button", { name: "解除关联" })[1]);
  await waitFor(() =>
    expect(
      screen.getByRole("combobox", { name: "版本选择" }).textContent,
    ).toContain("1.0"),
  );
  expect(screen.queryByRole("alert")).toBeNull();
});

test("opening details fetches artwork before the gallery tab and follows version changes", async () => {
  setup();
  await screen.findByRole("tabpanel", { name: "概览" });
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.media.refresh", {
    game_id: "v1", force: false, automatic: true,
  }));
  expect(screen.queryByRole("tabpanel", { name: "图库" })).toBeNull();
  fireEvent.click(screen.getByRole("combobox", { name: "版本选择" }));
  const option = screen.getByRole("option", { name: "2.0" });
  fireEvent.pointerDown(option, { pointerType: "touch" });
  fireEvent.click(option);
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.media.refresh", {
    game_id: "v2", force: false, automatic: true,
  }));
});

test("opening unavailable details does not start artwork discovery", async () => {
  setup((data) => { data.versions[0].available = false; });
  await screen.findByRole("tabpanel", { name: "概览" });
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "games.media.refresh")).toHaveLength(0);
});

test("coverage shows its actual counts and provenance without manual status controls", async () => {
  setup();
  await screen.findByRole("progressbar");
  const overview = screen.getByRole("tabpanel", { name: "概览" });
  expect(within(overview).getByText("累计游玩")).toBeTruthy();
  expect(within(overview).getByText("本版本游玩")).toBeTruthy();
  expect(within(overview).getByText("最近游玩")).toBeTruthy();
  expect(within(overview).getByText("25.0% · 25 / 100")).toBeTruthy();
  expect(
    within(overview).getByText("其中 5 个对白块继承自其他版本"),
  ).toBeTruthy();
  expect(screen.queryByRole("combobox", { name: "游玩状态" })).toBeNull();
  fireEvent.click(screen.getByRole("tab", { name: "图库" }));
  expect(screen.queryByRole("tabpanel", { name: "概览" })).toBeNull();
  expect(screen.getByRole("tabpanel", { name: "图库" })).toBeTruthy();
});

test("automatic selection lives in the version menu while explicit defaults stay disabled below", async () => {
  const { data } = setup((data) => {
    data.default_game_id = "v1";
    data.automatic_game_id = "v2";
  });
  fireEvent.click(await screen.findByRole("tab", { name: "版本" }));
  const defaults = screen.getAllByRole("button", { name: "设为默认启动" });
  expect(defaults).toHaveLength(2);
  expect(defaults[0]).toHaveProperty("disabled", true);
  expect(defaults[1]).toHaveProperty("disabled", false);
  expect(screen.queryByRole("button", { name: "恢复自动选择版本" })).toBeNull();
  fireEvent.click(screen.getByRole("combobox", { name: "版本选择" }));
  const automatic = screen.getByRole("option", { name: /自动选择/ });
  expect(
    automatic.querySelector(".select-option-description")?.textContent,
  ).toBe("2.0");
  fireEvent.pointerDown(automatic, { pointerType: "touch" });
  fireEvent.click(automatic);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.details.update", {
      work_id: "work",
      fields: { default_game_id: "" },
    }),
  );
  await waitFor(() =>
    expect(
      screen.getByRole("combobox", { name: "版本选择" }).textContent,
    ).toContain("自动选择"),
  );
  expect(data.default_game_id).toBe("");
  for (const button of screen.getAllByRole("button", { name: "设为默认启动" }))
    await waitFor(() => expect(button).toHaveProperty("disabled", false));
  expect(call).not.toHaveBeenCalledWith("games.activate", expect.anything());
  expect(call).not.toHaveBeenCalledWith("games.launch", expect.anything());
  fireEvent.click(screen.getAllByRole("button", { name: "设为默认启动" })[1]);
  await waitFor(() =>
    expect(
      screen.getAllByRole("button", { name: "设为默认启动" })[1],
    ).toHaveProperty("disabled", true),
  );
  expect(data.default_game_id).toBe("v2");
  expect(screen.getByRole("combobox", { name: "版本选择" }).textContent).toBe(
    "2.0",
  );
});

test("unsupported engines show an unavailable reading state", async () => {
  setup((data) => {
    data.reading.status = "unsupported";
    data.reading.total = 0;
    data.selected.engine = "unity_mono";
  });
  await screen.findByRole("tab", { name: "概览" });
  expect(screen.getAllByText("暂不可统计").length).toBe(1);
  expect(screen.queryByRole("progressbar")).toBeNull();
});

test("back waits for an in-flight note save and keeps the note if saving fails", async () => {
  const { onClose, data } = setup();
  const input = await screen.findByRole("textbox", { name: "个人备注" });
  fireEvent.change(input, { target: { value: "My route notes" } });
  const original = vi.mocked(call).getMockImplementation()!;
  let reject!: (err: Error) => void;
  const pending = new Promise<void>((_, fail) => {
    reject = fail;
  });
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.details.update") await pending;
    return original(method, params);
  });
  fireEvent.blur(input);
  fireEvent.click(screen.getByRole("button", { name: "返回游戏库" }));
  expect(onClose).not.toHaveBeenCalled();
  await act(async () => reject(new Error("Disk unavailable")));
  expect(onClose).not.toHaveBeenCalled();
  expect(input).toHaveProperty("value", "My route notes");
  vi.mocked(call).mockImplementation(original);
  fireEvent.click(screen.getByRole("button", { name: "返回游戏库" }));
  await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
  expect(data.notes).toBe("My route notes");
});

test("favorite, version defaults and play history use work-scoped APIs", async () => {
  setup();
  fireEvent.click(await screen.findByRole("button", { name: "收藏" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.details.update", {
      work_id: "work",
      fields: { favorite: true },
    }),
  );
  fireEvent.click(screen.getByRole("tab", { name: "版本" }));
  const defaults = screen.getAllByRole("button", { name: "设为默认启动" });
  await waitFor(() => expect(defaults[0]).toHaveProperty("disabled", false));
  fireEvent.click(defaults[0]);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.details.update", {
      work_id: "work",
      fields: { default_game_id: "v1" },
    }),
  );
  fireEvent.click(screen.getByRole("tab", { name: "游玩记录" }));
  expect(screen.getByText("首次游玩")).toBeTruthy();
  expect(screen.getByText("最近 30 天")).toBeTruthy();
  expect(screen.getByRole("meter", { name: "2026-10-24" })).toBeTruthy();
});

test("play history shows at most twenty records and loads consecutive pages with bounded navigation", async () => {
  setup((data) => setHistory(data, 45));
  fireEvent.click(await screen.findByRole("tab", { name: "游玩记录" }));
  const records = () =>
    screen.getAllByText(/^history-\d+$/).map((element) => element.textContent);
  expect(records()).toEqual(
    Array.from({ length: 20 }, (_, index) => `history-${index + 1}`),
  );
  expect(screen.getByText("1 / 3")).toBeTruthy();
  expect(screen.getByRole("button", { name: "上一页" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(call).not.toHaveBeenCalledWith("games.playtime", expect.anything());

  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText("history-21");
  expect(records()).toEqual(
    Array.from({ length: 20 }, (_, index) => `history-${index + 21}`),
  );
  expect(screen.getByText("2 / 3")).toBeTruthy();
  expect(call).toHaveBeenCalledWith("games.playtime", {
    work_id: "work",
    game_id: "v1",
    offset: 20,
    limit: 20,
  });

  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByText("history-41");
  expect(records()).toEqual(
    Array.from({ length: 5 }, (_, index) => `history-${index + 41}`),
  );
  expect(screen.getByText("3 / 3")).toBeTruthy();
  expect(screen.getByRole("button", { name: "下一页" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(call).toHaveBeenCalledWith("games.playtime", {
    work_id: "work",
    game_id: "v1",
    offset: 40,
    limit: 20,
  });

  fireEvent.click(screen.getByRole("button", { name: "上一页" }));
  await screen.findByText("history-21");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "上一页" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "上一页" }));
  await screen.findByText("history-1");
  expect(records()).toHaveLength(20);
  expect(screen.getByRole("button", { name: "上一页" })).toHaveProperty(
    "disabled",
    true,
  );
});

test.each([0, 20])(
  "play history with %i records fits on one page without pagination",
  async (count) => {
    setup((data) => setHistory(data, count));
    fireEvent.click(await screen.findByRole("tab", { name: "游玩记录" }));
    expect(screen.queryAllByText(/^history-\d+$/)).toHaveLength(count);
    expect(screen.queryByRole("button", { name: "上一页" })).toBeNull();
    expect(screen.queryByRole("button", { name: "下一页" })).toBeNull();
    expect(call).not.toHaveBeenCalledWith("games.playtime", expect.anything());
  },
);

test("history page loading prevents repeated navigation and failed pages can be retried", async () => {
  setup((data) => setHistory(data, 41));
  fireEvent.click(await screen.findByRole("tab", { name: "游玩记录" }));
  const original = vi.mocked(call).getMockImplementation()!;
  let reject!: (error: Error) => void;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "games.playtime"
      ? new Promise((_, fail) => {
          reject = fail;
        })
      : original(method, params),
  );
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "下一页" })).toHaveProperty(
      "disabled",
      true,
    );
    expect(screen.getByRole("button", { name: "上一页" })).toHaveProperty(
      "disabled",
      true,
    );
  });
  await act(async () => reject(new Error("History unavailable")));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "History unavailable",
  );
  expect(screen.queryAllByText(/^history-\d+$/)).toHaveLength(0);
  vi.mocked(call).mockImplementation(original);
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("history-21");
  expect(screen.getAllByText(/^history-\d+$/)).toHaveLength(20);
  expect(screen.getByText("2 / 3")).toBeTruthy();
  expect(screen.getByRole("button", { name: "下一页" })).toHaveProperty(
    "disabled",
    false,
  );
});

test("detail favorites update immediately without refreshing metadata, playtime or gallery", async () => {
  const { data } = setup();
  await screen.findByRole("button", { name: "收藏" });
  const original = vi.mocked(call).getMockImplementation()!;
  let reject!: (error: Error) => void;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "games.details.update"
      ? new Promise((_, fail) => {
          reject = fail;
        })
      : original(method, params),
  );
  vi.mocked(call).mockClear();
  fireEvent.click(screen.getByRole("button", { name: "收藏" }));
  expect(screen.getByRole("button", { name: "取消收藏" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(screen.getByRole("combobox", { name: "版本选择" })).toHaveProperty(
    "disabled",
    false,
  );
  expect(data.favorite).toBe(false);
  await waitFor(() => expect(reject).toBeTypeOf("function"));
  await act(async () => reject(new Error("Save failed")));
  expect(screen.getByRole("button", { name: "收藏" })).toHaveProperty(
    "disabled",
    false,
  );
  expect(screen.getByRole("alert").textContent).toContain("Save failed");
  expect(vi.mocked(call).mock.calls.map(([method]) => method)).toEqual([
    "games.details.update",
  ]);
});

test("saving a version label keeps other controls available without reloading library details", async () => {
  const { data } = setup();
  fireEvent.click(await screen.findByRole("tab", { name: "版本" }));
  client.setQueryData(["game-details", "work", "v2"], {
    ...structuredClone(data),
    selected: structuredClone(data.versions[1]),
  });
  client.setQueryData(
    ["library", "works"],
    [{ work_id: "work", game_id: "v1", version_label: "" }],
  );
  const original = vi.mocked(call).getMockImplementation()!;
  let finish!: () => void;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.versions.update")
      await new Promise<void>((resolve) => {
        finish = resolve;
      });
    return original(method, params);
  });
  vi.mocked(call).mockClear();
  const inputs = screen.getAllByRole("textbox", { name: "版本别名" });
  expect(inputs[0]).toHaveProperty("value", "1.0");
  expect(inputs[1]).toHaveProperty("value", "2.0");
  fireEvent.blur(inputs[0]);
  expect(call).not.toHaveBeenCalledWith(
    "games.versions.update",
    expect.anything(),
  );
  fireEvent.change(inputs[0], { target: { value: "  First edition  " } });
  fireEvent.blur(inputs[0]);
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  expect(inputs[0]).toHaveProperty("disabled", true);
  expect(inputs[1]).toHaveProperty("disabled", false);
  for (const name of ["添加安装版本", "关联已有版本", "启动游戏"])
    expect(screen.getByRole("button", { name })).toHaveProperty(
      "disabled",
      false,
    );
  for (const button of screen.getAllByRole("button", { name: "设为默认启动" }))
    expect(button).toHaveProperty("disabled", false);
  expect(screen.getByRole("combobox", { name: "版本选择" })).toHaveProperty(
    "disabled",
    false,
  );
  vi.mocked(native.window).mockResolvedValue(undefined as never);
  fireEvent.click(screen.getAllByRole("button", { name: "打开目录" })[0]);
  expect(native.window).toHaveBeenCalledWith("open_game_directory", "v1");
  await act(async () => finish());
  await waitFor(() => expect(inputs[0]).toHaveProperty("disabled", false));
  expect(
    screen.getByRole("combobox", { name: "版本选择" }).textContent,
  ).toContain("First edition");
  expect(inputs[0]).toHaveProperty("value", "First edition");
  expect(
    client.getQueryData<GameDetails>(["game-details", "work", "v2"])
      ?.versions[0].version_label,
  ).toBe("First edition");
  expect(
    client.getQueryData<GameDetails>(["game-details", "work", "v2"])?.selected
      .version_label,
  ).toBe("");
  expect(client.getQueryData(["library", "works"])).toEqual([
    { work_id: "work", game_id: "v1", version_label: "First edition" },
  ]);
  expect(
    vi
      .mocked(call)
      .mock.calls.filter(([method]) => method !== "games.works.media"),
  ).toEqual([
    ["games.versions.update", { game_id: "v1", label: "First edition" }],
  ]);
});

test("a failed version label save keeps the draft for retry and allows clearing the alias", async () => {
  const { notify } = setup((data) => {
    data.versions[0].version_label = "Old alias";
  });
  fireEvent.click(await screen.findByRole("tab", { name: "版本" }));
  const original = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.versions.update") throw new Error("Save failed");
    return original(method, params);
  });
  const input = screen.getAllByRole("textbox", { name: "版本别名" })[0];
  fireEvent.change(input, { target: { value: "New alias" } });
  fireEvent.blur(input);
  await waitFor(() =>
    expect(notify).toHaveBeenCalledWith("Error: Save failed"),
  );
  expect(input).toHaveProperty("value", "New alias");
  expect(input).toHaveProperty("disabled", false);
  expect(
    screen.getByRole("combobox", { name: "版本选择" }).textContent,
  ).toContain("Old alias");
  vi.mocked(call).mockImplementation(original);
  fireEvent.blur(input);
  await waitFor(() =>
    expect(
      screen.getByRole("combobox", { name: "版本选择" }).textContent,
    ).toContain("New alias"),
  );
  fireEvent.change(input, { target: { value: "  " } });
  fireEvent.blur(input);
  await waitFor(() =>
    expect(
      screen.getByRole("combobox", { name: "版本选择" }).textContent,
    ).toContain("1.0"),
  );
  expect(screen.queryByRole("alert")).toBeNull();
});
