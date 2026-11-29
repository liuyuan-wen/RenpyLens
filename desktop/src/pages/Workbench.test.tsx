import { UiProvider } from "@renpylens/ui";
// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  render,
  screen,
  act,
  cleanup,
  waitFor,
  fireEvent,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Workbench from "./Workbench";
import { call, native, subscribe } from "../api";
import { SettingsProvider } from "../state";
import { ShortcutProvider } from "../shortcuts";
import type { InitialState, Task, LibraryGame } from "../domain";
import type { WorkbenchView } from "../../../packages/protocol";
vi.mock("../api", () => ({
  call: vi.fn(),
  listenNative: vi.fn(async () => () => {}),
  subscribe: vi.fn(async () => () => {}),
  native: { window: vi.fn(), chooseFile: vi.fn() },
}));
vi.mock("@tauri-apps/api/event", () => ({
  listen: vi.fn(async () => () => {}),
}));
beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("requestAnimationFrame", (callback: () => void) =>
    setTimeout(callback, 0),
  );
  vi.stubGlobal("cancelAnimationFrame", clearTimeout);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  sessionStorage.clear();
  vi.restoreAllMocks();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

test("a new workbench receives the draft before storing or acknowledging its view", async () => {
  let receive: (value: WorkbenchView) => void = () => {};
  const transfer = new Promise<WorkbenchView>((resolve) => (receive = resolve));
  const state = {
    scope: { game_id: "game" },
    settings: { target_lang: "Chinese" },
    messages: {},
    games: [{ game_id: "game", title: "Test game" }],
    task: { state: "idle" },
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "texts.query")
      return { entries: [], total: 0, offset: 0 } as never;
    if (method === "texts.save")
      return {
        ...(await transfer).selected,
        ...params,
        id: "entry",
        translation: (params as any).translation,
        is_manual: true,
        version: "43",
      } as never;
    return [] as never;
  });
  vi.mocked(native.window).mockImplementation(async (action) =>
    action === "workbench_ready" ? transfer : null,
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <UiProvider
        text={(key) =>
          key === "common.close"
            ? "关闭"
            : key === "common.retry"
              ? "Retry"
              : key
        }
      >
        <SettingsProvider>
          <Workbench />
        </SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  await waitFor(() =>
    expect(native.window).toHaveBeenCalledWith("workbench_ready"),
  );
  expect(native.window).not.toHaveBeenCalledWith(
    "store_workbench",
    expect.anything(),
  );
  const view: WorkbenchView = {
    tab: "translation",
    game: "game",
    search: "",
    status: "all",
    page: 2,
    scroll: 73,
    selected: {
      game_id: "game",
      target_lang: "Chinese",
      source: "Transferred source",
      translation: "Saved",
      id: "entry",
      version: "42",
      character_id: "",
      speaker: "",
      entry_type: "dialogue",
      is_manual: false,
    },
    draft: "Unsaved draft",
  };
  await act(async () => receive(view));
  await waitFor(() =>
    expect(
      screen.getByRole("textbox", { name: "workbench.translation" }),
    ).toHaveProperty("value", "Unsaved draft"),
  );
  expect(native.window).toHaveBeenCalledWith("store_workbench", { ...view, characterId: null });
  await waitFor(() =>
    expect(native.window).toHaveBeenCalledWith("workbench_received"),
  );
});

function setupTranslationEditor(
  write = vi.fn(async (_params: any) => {}),
  options: { total?: number; selected?: number; task?: string; retranslate?: (params: any) => Promise<unknown> } = {},
) {
  const entry = {
    id: "entry",
    game_id: "game",
    target_lang: "Chinese",
    source: "Hello there",
    translation: "你好",
    version: "1",
    is_manual: false,
    speaker: "",
    entry_type: "dialogue",
    character_id: "",
  };
  const entries = Array.from({ length: options.total ?? 1 }, (_, index) =>
    index === (options.selected ?? 0)
      ? entry
      : {
          ...entry,
          id: `entry-${index}`,
          source: `Source ${index}`,
          translation: `Translation ${index}`,
        },
  );
  let stored = {
    tab: "translation",
    game: "game",
    search: "",
    status: "all",
    page: 0,
    selected: { ...entry },
    draft: entry.translation,
    scroll: 0,
  } satisfies WorkbenchView;
  let flush: (() => Promise<boolean>) | null = null;
  vi.mocked(native.window).mockImplementation(async (action, value) => {
    if (action === "workbench_ready") return structuredClone(stored);
    if (action === "store_workbench")
      stored = structuredClone(value) as typeof stored;
    return null;
  });
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get")
      return {
        scope: { game_id: "game" },
        settings: {
          target_lang: "Chinese",
          shortcuts: {
            workbench_next: "Alt+Down",
            workbench_previous: "Alt+Up",
            workbench_retranslate: "Ctrl+Enter",
          },
        },
        capabilities: { platform: "windows" },
        shortcut_actions: [
          "workbench_next",
          "workbench_previous",
          "workbench_retranslate",
        ].map((id) => ({
          id,
          scope: "workbench_texts",
          group: "workbench",
          allow_in_input: true,
        })),
        games: [{ game_id: "game", title: "Test game" }],
        task: { state: options.task ?? "idle" },
        messages: {
          "workbench.translation": "当前译文",
          "workbench.save_translation": "保存译文",
          "desktop.unsaved": "有未保存的更改",
          "workbench.tag_manual": "人工",
        },
      } as never;
    if (method === "texts.query") {
      const offset = (params as { offset: number }).offset;
      return {
        entries: entries
          .slice(offset, offset + 200)
          .map((item) => ({ ...item })),
        total: entries.length,
        offset,
      } as never;
    }
    if (method === "texts.save") {
      await write(params);
      expect((params as any).expected_version).toBe(entry.version);
      Object.assign(entry, {
        translation: (params as any).translation,
        is_manual: true,
        version: String(Number(entry.version) + 1),
      });
      return { ...entry } as never;
    }
    if (method === "texts.retranslate" && options.retranslate)
      return await options.retranslate(params) as never;
    if (method === "texts.retranslate")
      return {
        ...entry,
        translation: "Retranslated",
        version: "next",
      } as never;
    return [] as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const rendered = render(
    <QueryClientProvider client={client}>
      <UiProvider
        text={(key) =>
          key === "common.close"
            ? "关闭"
            : key === "common.retry"
              ? "Retry"
              : key
        }
      >
        <SettingsProvider>
          <ShortcutProvider>
            <Workbench
              registerFlush={(value) => {
                flush = value;
              }}
            />
          </ShortcutProvider>
        </SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  return {
    ...rendered,
    entry,
    entries,
    write,
    flush: () => flush!(),
    stored: () => stored,
  };
}

test("search input stays immediate while text queries wait for typing to settle", async () => {
  setupTranslationEditor();
  await screen.findByRole("textbox", { name: "当前译文" });
  const search = screen.getByRole("textbox", { name: "workbench.search" });
  const before = vi.mocked(call).mock.calls.filter(([method]) => method === "texts.query").length;
  vi.useFakeTimers();
  fireEvent.change(search, { target: { value: "a" } });
  fireEvent.change(search, { target: { value: "ab" } });
  fireEvent.change(search, { target: { value: "abc" } });
  expect(search).toHaveProperty("value", "abc");
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "texts.query")).toHaveLength(before);
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  const queries = vi.mocked(call).mock.calls.filter(([method]) => method === "texts.query").slice(before);
  expect(queries).toHaveLength(1);
  expect(queries[0][1]).toMatchObject({ search: "abc" });
});

test("keyboard selection follows filtered pages, crosses page boundaries and stops at both ends", async () => {
  const editor = setupTranslationEditor(undefined, {
    total: 201,
    selected: 199,
  });
  await screen.findByRole("textbox", { name: "当前译文" });
  fireEvent.keyDown(window, { key: "ArrowDown", altKey: true });
  await waitFor(() => expect(editor.stored().selected.id).toBe("entry-200"));
  expect(editor.stored().page).toBe(1);
  expect(call).toHaveBeenCalledWith(
    "texts.query",
    expect.objectContaining({ offset: 200, search: "", status: "all" }),
    expect.objectContaining({ signal: expect.any(AbortSignal) }),
  );
  fireEvent.keyDown(window, { key: "ArrowDown", altKey: true });
  await waitFor(() =>
    expect(screen.getByRole("textbox", { name: "当前译文" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  expect(editor.stored().selected.id).toBe("entry-200");
  fireEvent.keyDown(window, { key: "ArrowUp", altKey: true });
  await waitFor(() => expect(editor.stored().selected.id).toBe("entry"));
  expect(editor.stored().page).toBe(0);
});

test("a failed save blocks shortcut selection and keeps the draft; retranslation uses the latest saved version", async () => {
  const write = vi
    .fn()
    .mockRejectedValueOnce(Error("Disk unavailable"))
    .mockResolvedValue(undefined);
  const editor = setupTranslationEditor(write, { total: 2 });
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  await act(async () => {
    fireEvent.keyDown(input, { key: "ArrowUp", altKey: true });
  });
  expect(editor.stored().selected.id).toBe("entry");
  fireEvent.change(input, { target: { value: "Latest draft" } });
  fireEvent.keyDown(input, { key: "ArrowDown", altKey: true });
  await screen.findByText("Error: Disk unavailable");
  expect(editor.stored().selected.id).toBe("entry");
  expect(input).toHaveProperty("value", "Latest draft");
  fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith(
      "texts.retranslate",
      expect.objectContaining({ expected_version: "2" }),
    ),
  );
  expect(write).toHaveBeenLastCalledWith(
    expect.objectContaining({
      translation: "Latest draft",
      expected_version: "1",
    }),
  );
  await waitFor(() => expect(input).toHaveProperty("value", "Retranslated"));
});

test("translation task activity disables retranslation in a detached workbench", async () => {
  history.replaceState(null, "", "?window=workbench");
  const editor = setupTranslationEditor(undefined, { task: "running" });
  await screen.findByRole("textbox", { name: "当前译文" });
  fireEvent.keyDown(window, { key: "Enter", ctrlKey: true });
  await act(async () => {});
  expect(call).not.toHaveBeenCalledWith("texts.retranslate", expect.anything());
  expect(call).not.toHaveBeenCalledWith("tasks.start", expect.anything());
  editor.unmount();
  history.replaceState(null, "", "/");
});

test("streamed retranslation previews never enter the autosaved draft", async () => {
  let progress: Parameters<typeof subscribe>[0] = () => {};
  const off = vi.fn();
  vi.mocked(subscribe).mockImplementation(async (callback) => {
    progress = callback;
    return off;
  });
  let finish: (value: unknown) => void = () => {};
  const response = new Promise((resolve) => { finish = resolve; });
  const retranslate = vi.fn((_params: any) => response);
  const editor = setupTranslationEditor(undefined, { retranslate });
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  await waitFor(() => expect(input).toHaveProperty("value", "你好"));
  fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
  await waitFor(() => expect(retranslate).toHaveBeenCalledOnce());
  const params = retranslate.mock.calls[0][0] as any;
  const event = { ...params, text: "新的半句", state: "partial" };
  act(() => progress("retranslation_progress", { ...event, request_id: "stale" }));
  expect(input).toHaveProperty("value", "你好");
  act(() => progress("retranslation_progress", event));
  expect(input).toHaveProperty("value", "新的半句");
  expect(input).toHaveProperty("disabled", true);
  expect(editor.stored().draft).toBe("你好");
  await new Promise((resolve) => setTimeout(resolve, 650));
  expect(editor.write).not.toHaveBeenCalled();
  await act(async () => finish({ ...editor.entry, translation: "完整的新译文", version: "2" }));
  await waitFor(() => expect(input).toHaveProperty("value", "完整的新译文"));
  expect(editor.write).not.toHaveBeenCalled();
  expect(off).toHaveBeenCalled();
  act(() => progress("retranslation_progress", { ...event, text: "迟到的内容" }));
  expect(input).toHaveProperty("value", "完整的新译文");
});

test("failed streamed retranslation restores the saved translation", async () => {
  let progress: Parameters<typeof subscribe>[0] = () => {};
  vi.mocked(subscribe).mockImplementation(async (callback) => {
    progress = callback;
    return () => {};
  });
  let reject: (error: Error) => void = () => {};
  const response = new Promise((_, fail) => { reject = fail; });
  const retranslate = vi.fn((_params: any) => response);
  const editor = setupTranslationEditor(undefined, { retranslate });
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  await waitFor(() => expect(input).toHaveProperty("value", "你好"));
  fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
  await waitFor(() => expect(retranslate).toHaveBeenCalledOnce());
  act(() => progress("retranslation_progress", { ...retranslate.mock.calls[0][0], text: "半句", state: "partial" }));
  expect(input).toHaveProperty("value", "半句");
  await act(async () => reject(Error("offline")));
  await screen.findByText("Error: offline");
  expect(input).toHaveProperty("value", "你好");
  expect(editor.write).not.toHaveBeenCalled();
});

async function setupDivider() {
  const editor = setupTranslationEditor();
  await screen.findByRole("textbox", { name: "当前译文" });
  const handle = screen.getByRole("separator", {
    name: "workbench.resize_panes",
  });
  Object.defineProperty(
    editor.container.querySelector(".workbench-content")!,
    "clientWidth",
    { value: 1008 },
  );
  Object.defineProperty(handle, "offsetWidth", { value: 8 });
  vi.spyOn(
    editor.container.querySelector(".text-list")!,
    "getBoundingClientRect",
  ).mockReturnValue({ width: 500 } as DOMRect);
  let captured = false;
  handle.setPointerCapture = vi.fn(() => {
    captured = true;
  });
  handle.hasPointerCapture = vi.fn(() => captured);
  handle.releasePointerCapture = vi.fn(() => {
    captured = false;
  });
  vi.stubGlobal(
    "PointerEvent",
    class extends MouseEvent {
      readonly pointerId: number;
      constructor(type: string, init: PointerEventInit = {}) {
        super(type, init);
        this.pointerId = init.pointerId ?? 1;
      }
    },
  );
  return { ...editor, handle };
}

test("dragging the divider resizes both panes, respects minimum widths and stores the final ratio", async () => {
  const editor = await setupDivider();
  fireEvent.pointerDown(editor.handle, {
    pointerId: 1,
    button: 0,
    clientX: 500,
  });
  fireEvent.pointerMove(editor.handle, { pointerId: 1, clientX: 850 });
  expect(editor.handle.getAttribute("aria-valuenow")).toBe("77");
  fireEvent.pointerMove(editor.handle, { pointerId: 1, clientX: 100 });
  expect(editor.handle.getAttribute("aria-valuenow")).toBe("20");
  fireEvent.pointerMove(editor.handle, { pointerId: 1, clientX: 650 });
  expect(editor.handle.getAttribute("aria-valuenow")).toBe("65");
  expect(editor.stored()).not.toHaveProperty("splitRatio");
  fireEvent.pointerUp(editor.handle, { pointerId: 1, clientX: 650 });
  await waitFor(() =>
    expect(editor.stored()).toHaveProperty("splitRatio", 0.65),
  );
  expect(JSON.parse(sessionStorage.getItem("workbench")!)).toHaveProperty(
    "splitRatio",
    0.65,
  );
  expect(editor.handle.releasePointerCapture).toHaveBeenCalledWith(1);
  expect(
    editor.container.querySelector<HTMLElement>(".workbench-content")!.style
      .gridTemplateColumns,
  ).toContain("0.65fr");
  expect(screen.getByRole("textbox", { name: "当前译文" })).toHaveProperty(
    "value",
    "你好",
  );
  expect(editor.write).not.toHaveBeenCalled();
});

test("cancelling a divider drag or losing window focus restores the committed layout", async () => {
  const editor = await setupDivider();
  const original = editor.handle.getAttribute("aria-valuenow");
  for (const cancel of [
    () => fireEvent.pointerCancel(editor.handle),
    () => fireEvent.blur(window),
  ]) {
    fireEvent.pointerDown(editor.handle, {
      pointerId: 1,
      button: 0,
      clientX: 500,
    });
    fireEvent.pointerMove(editor.handle, { pointerId: 1, clientX: 650 });
    expect(editor.handle.getAttribute("aria-valuenow")).toBe("65");
    cancel();
    expect(editor.handle.getAttribute("aria-valuenow")).toBe(original);
    expect(editor.container.querySelector(".is-resizing")).toBeNull();
    expect(editor.stored()).not.toHaveProperty("splitRatio");
  }
});

test("keyboard resizing persists through workbench transfer and reopening", async () => {
  const editor = await setupDivider();
  fireEvent.keyDown(editor.handle, { key: "ArrowRight" });
  expect(editor.handle.getAttribute("aria-valuenow")).toBe("51");
  await waitFor(() =>
    expect(editor.stored()).toHaveProperty("splitRatio", 0.51),
  );
  fireEvent.click(screen.getByRole("button", { name: "desktop.detach" }));
  await waitFor(() =>
    expect(native.window).toHaveBeenCalledWith(
      "detach_workbench",
      expect.objectContaining({ splitRatio: 0.51 }),
    ),
  );
  editor.unmount();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <UiProvider text={(key) => (key === "common.close" ? "关闭" : key)}>
        <SettingsProvider>
          <Workbench />
        </SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  await screen.findByRole("textbox", { name: "当前译文" });
  expect(
    screen
      .getByRole("separator", { name: "workbench.resize_panes" })
      .getAttribute("aria-valuenow"),
  ).toBe("51");
});

test("translation edits debounce into a manual save and flush the persisted view before leaving", async () => {
  const editor = setupTranslationEditor();
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  fireEvent.change(input, { target: { value: "第一稿" } });
  fireEvent.change(input, { target: { value: "最终译文" } });
  expect(editor.write).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "保存译文" })).toBeNull();
  expect(screen.queryByText("有未保存的更改")).toBeNull();
  await waitFor(() => expect(editor.entry.translation).toBe("最终译文"), {
    timeout: 1800,
  });
  expect(editor.write).toHaveBeenCalledTimes(1);
  expect(
    editor.container.querySelector(".translation-heading")?.textContent,
  ).toBe("当前译文人工");
  await act(async () => {
    expect(await editor.flush()).toBe(true);
  });
  expect(editor.stored().selected).toMatchObject({
    translation: "最终译文",
    is_manual: true,
    version: "2",
  });
  expect(editor.stored().draft).toBe("最终译文");
});

test("an in-flight translation save preserves newer typing and uses the committed version for the next write", async () => {
  let finish: () => void = () => {};
  const first = new Promise<void>((resolve) => {
    finish = resolve;
  });
  const write = vi.fn().mockReturnValueOnce(first).mockResolvedValue(undefined);
  const editor = setupTranslationEditor(write);
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  fireEvent.change(input, { target: { value: "第一稿" } });
  fireEvent.blur(input);
  await waitFor(() => expect(write).toHaveBeenCalledTimes(1));
  fireEvent.change(input, { target: { value: "更新的译文" } });
  await act(async () => {
    finish();
    expect(await editor.flush()).toBe(true);
  });
  expect(input).toHaveProperty("value", "更新的译文");
  expect(editor.entry.translation).toBe("更新的译文");
  expect(
    write.mock.calls.map(([params]) => [
      params.translation,
      params.expected_version,
    ]),
  ).toEqual([
    ["第一稿", "1"],
    ["更新的译文", "2"],
  ]);
});

test("a failed autosave keeps the draft and blocks leaving until retry, then transfers the saved version", async () => {
  const write = vi
    .fn()
    .mockRejectedValueOnce(new Error("保存失败"))
    .mockRejectedValueOnce(new Error("保存失败"))
    .mockResolvedValue(undefined);
  const editor = setupTranslationEditor(write);
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  fireEvent.change(input, { target: { value: "需要保留的译文" } });
  await act(async () => {
    expect(await editor.flush()).toBe(false);
  });
  expect(screen.getByRole("alert").textContent).toContain("保存失败");
  expect(input).toHaveProperty("value", "需要保留的译文");
  fireEvent.click(screen.getByRole("button", { name: "desktop.detach" }));
  await waitFor(() => expect(write).toHaveBeenCalledTimes(2));
  expect(
    vi
      .mocked(native.window)
      .mock.calls.some(([action]) => action === "detach_workbench"),
  ).toBe(false);
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "desktop.detach" })).toHaveProperty("disabled", false),
  );
  fireEvent.click(screen.getByRole("button", { name: "desktop.detach" }));
  await waitFor(() =>
    expect(native.window).toHaveBeenCalledWith(
      "detach_workbench",
      expect.objectContaining({
        selected: expect.objectContaining({
          translation: "需要保留的译文",
          version: "2",
        }),
        draft: "需要保留的译文",
      }),
    ),
  );
  expect(screen.queryByRole("alert")).toBeNull();
});

test("composition text waits until input is committed before autosaving", async () => {
  const editor = setupTranslationEditor();
  const input = await screen.findByRole("textbox", { name: "当前译文" });
  fireEvent.compositionStart(input);
  fireEvent.change(input, { target: { value: "nihao" } });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 700));
  });
  expect(editor.write).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "你好呀" } });
  fireEvent.compositionEnd(input);
  await waitFor(() => expect(editor.entry.translation).toBe("你好呀"), {
    timeout: 1800,
  });
  expect(editor.write).toHaveBeenCalledTimes(1);
});

function setupWorkbench(
  game = "",
  platform = "windows",
  task: Partial<Task> = {},
  options: {
    currentGame?: string;
    savedGames?: Array<{ game_id: string; title: string }>;
    libraryGames?: Array<Pick<LibraryGame, "game_id" | "game_version">>;
    failureCount?: number;
  } = {},
) {
  if (game) sessionStorage.setItem("workbench", JSON.stringify({ tab: "translation" }));
  const state = {
    runtime:{contributions:{actions:[],sections:[],settings:[],pages:[],shortcuts:[]},states:{font:'ready'},available:{'fonts.adaptation':{plugin_id:'font',generation:1}}},
    scope: { game_id: game },
    game: options.currentGame ? { cache_id: options.currentGame } : null,
    settings: { target_lang: "Chinese" },
    capabilities: { platform },
    messages: {
      "desktop.choose_game": "拖入游戏，或点击这里选择",
      "workbench.choose_game": "选择游戏",
      "workbench.current_game_option": "当前游戏",
      "file.choose_game": "选择游戏",
      "workbench.clear_translations": "清除翻译",
      "workbench.delete_game": "清理本游戏",
      "workbench.delete_characters": "删除角色与专名",
      "workbench.remove_from_library": "从游戏库移除",
      "workbench.delete_confirm": "删除",
      "dialog.clear_cache_title": "清除翻译缓存",
      "dialog.clear_cache_confirm": "清除",
      "dialog.clear_cache_names": "同时清理名词表",
      "dialog.clear_cache_names_tip": "包含本游戏各语言的名词、译名和备注。",
      "dialog.clear_cache_manual": "同时删除人工校对",
      "dialog.clear_cache_manual_tip": "包括名词表中的人工修改。",
      "common.cancel": "取消",
      "common.close": "关闭",
      "workbench.empty": "暂无文本",
      "workbench.scan": "全文扫描",
      "workbench.scanning": "正在全文扫描…",
      "workbench.cancelling": "正在取消…",
      "bulk.translating": "正在批量翻译…",
      "workbench.retry_failed": "仅重试失败项",
      "bulk.summary": "已翻译 {written} · 已跳过 {skipped} · 失败 {failed}",
      "plugins.running": "正在运行插件…",
    },
    games:
      options.savedGames ??
      (game ? [{ game_id: game, title: "Test game" }] : []),
    task: {
      id: "task",
      state: "idle",
      progress: 0,
      total: 0,
      message: "",
      ...task,
    },
  };
  vi.mocked(native.window).mockResolvedValue(null);
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return { ...state } as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    if (method === "games.library")
      return (options.libraryGames ?? []) as never;
    if (method === "texts.query")
      return { entries: [], total: 0, offset: 0 } as never;
    if (method === "tasks.failures")
      return {
        scope: { ...state.scope, target_lang: "Chinese" },
        count: options.failureCount ?? 0,
      } as never;
    if (method === "texts.scope") {
      state.scope = { game_id: (params as { game_id: string }).game_id };
      return state.scope as never;
    }
    if (
      method === "games.delete" &&
      params &&
      "remove_from_library" in params &&
      params.remove_from_library
    ) {
      state.scope = { game_id: "" };
      state.games = [];
    }
    return [] as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <UiProvider
        text={(key) =>
          key === "common.close"
            ? "关闭"
            : key === "common.retry"
              ? "Retry"
              : key
        }
      >
        <SettingsProvider>
          <Workbench />
        </SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  return client;
}

test("empty workbench shows a game placeholder without an import button", async () => {
  setupWorkbench();
  const choose = await screen.findByRole("button", {
    name: "选择游戏",
  });
  expect(choose.textContent).toBe("选择游戏");
  expect(
    screen.queryByRole("button", { name: "拖入游戏，或点击这里选择" }),
  ).toBeNull();
  expect(screen.queryByRole("button", { name: "清除翻译" })).toBeNull();
  expect(screen.queryByRole("button", { name: "清理本游戏" })).toBeNull();
  expect(native.chooseFile).not.toHaveBeenCalled();
});

test("all four tabs share the game chooser and participate in keyboard navigation", async () => {
  const client = setupWorkbench();
  const empty = await screen.findByRole("heading", { name: "选择游戏" });
  expect(empty.parentElement?.querySelector(".empty-icon")).not.toBeNull();
  expect(screen.queryByRole("textbox", { name: "workbench.search" })).toBeNull();
  expect(screen.queryByRole("button", { name: "全文扫描" })).toBeNull();

  expect(screen.getAllByRole("tab").map((element) => element.textContent)).toEqual([
    "characters.title", "workbench.interface_tab", "characters.translation_tab", "fonts.workbench_tab",
  ]);
  const firstTab = screen.getByRole("tab", { name: "characters.title" });
  expect(firstTab.getAttribute("aria-selected")).toBe("true");
  fireEvent.keyDown(firstTab, { key: "ArrowRight" });
  await waitFor(() =>
    expect(screen.getByRole("tab", { name: "workbench.interface_tab" }).getAttribute("aria-selected")).toBe("true"),
  );
  expect(screen.getByRole("heading", { name: "选择游戏" })).toBe(empty);
  fireEvent.click(screen.getByRole("tab", { name: "characters.title" }));
  await waitFor(() =>
    expect(screen.getByRole("tab", { name: "characters.title" }).getAttribute("aria-selected")).toBe("true"),
  );
  expect(screen.getByRole("heading", { name: "选择游戏" })).toBe(empty);
  expect(screen.getByRole("button", { name: "选择游戏" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "characters.add" })).toBeNull();
  expect(client.getQueryCache().find({ queryKey: ["characters", ""] })).toBeUndefined();
  fireEvent.keyDown(screen.getByRole("tab", { name: "characters.title" }), { key: "End" });
  await waitFor(() => expect(screen.getByRole("tab", { name: "fonts.workbench_tab" }).getAttribute("aria-selected")).toBe("true"));
  expect(screen.getByRole("heading", { name: "选择游戏" })).toBe(empty);
  expect(client.getQueryCache().find({ queryKey: ["game-fonts", ""] })).toBeUndefined();
  fireEvent.keyDown(screen.getByRole("tab", { name: "fonts.workbench_tab" }), { key: "Home" });
  await waitFor(() => expect(screen.getByRole("tab", { name: "characters.title" }).getAttribute("aria-selected")).toBe("true"));
});

test.each(["", "game"])("window transfer errors stay visible on both tabs (game: %s)", async (game) => {
  setupWorkbench(game);
  await screen.findByRole("button", { name: "选择游戏" });
  fireEvent.click(screen.getByRole("tab", { name: "characters.translation_tab" }));
  await waitFor(() =>
    expect(screen.getByRole("tab", { name: "characters.translation_tab" }).getAttribute("aria-selected")).toBe("true"),
  );
  vi.mocked(native.window).mockImplementation(async (action) => {
    if (action === "detach_workbench") throw new Error("Window creation failed");
    return null;
  });
  fireEvent.click(screen.getByRole("button", { name: "desktop.detach" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Window creation failed");
  fireEvent.click(screen.getByRole("tab", { name: "characters.title" }));
  await waitFor(() =>
    expect(screen.getByRole("tab", { name: "characters.title" }).getAttribute("aria-selected")).toBe("true"),
  );
  fireEvent.click(screen.getByRole("button", { name: "desktop.detach" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Window creation failed");
});

test.each(["current", "saved"])(
  "%s game without scan capability disables full scan actions",
  async (scope) => {
    const client = setupWorkbench(
      "game",
      "windows",
      {},
      {
        currentGame: scope === "current" ? "game" : undefined,
        savedGames: [{ game_id: "game", title: "Native game" }],
      },
    );
    await screen.findByText("暂无文本");
    const capabilities = {
      realtime_text: true,
      speaker: true,
      choices: false,
      prefetch: false,
      offline_scan: false,
      runtime_scan: false,
    };
    act(() =>
      client.setQueryData<InitialState>(
        ["application"],
        (old) =>
          old && {
            ...old,
            game: old.game ? { ...old.game, capabilities } : null,
            games: old.games.map((game) => ({ ...game, capabilities })),
          },
      ),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "全文扫描" })).toHaveProperty(
        "disabled",
        true,
      ),
    );
    expect(
      screen.getByRole("button", { name: "workbench.bulk" }),
    ).toHaveProperty("disabled", true);
  },
);

test("current game is disabled without a homepage game while history remains selectable", async () => {
  setupWorkbench(
    "",
    "windows",
    {},
    {
      savedGames: [{ game_id: "saved-game", title: "Saved game" }],
    },
  );
  const choose = await screen.findByRole("button", { name: "选择游戏" });
  fireEvent.keyDown(choose, { key: "Enter" });
  const current = await screen.findByRole("menuitemradio", {
    name: "当前游戏",
  });
  expect(current.getAttribute("aria-disabled")).toBe("true");
  fireEvent.click(current);
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "texts.scope"),
  ).toBe(false);
  fireEvent.click(screen.getByRole("menuitemradio", { name: "Saved game" }));
  await screen.findByText("暂无文本");
  expect(call).toHaveBeenCalledWith("texts.scope", { game_id: "saved-game" });
  expect(choose.textContent).toBe("Saved game");
});

test("game choices and the selected value include library versions while selection uses the game ID", async () => {
  setupWorkbench(
    "older",
    "windows",
    {},
    {
      currentGame: "newer",
      savedGames: [
        { game_id: "older", title: "Same game" },
        { game_id: "newer", title: "Same game" },
        { game_id: "episode", title: "Story" },
        { game_id: "unknown", title: "Unknown version" },
      ],
      libraryGames: [
        { game_id: "older", game_version: "0.9.5" },
        { game_id: "newer", game_version: "v1.0" },
        { game_id: "episode", game_version: "Episode14" },
        { game_id: "unknown", game_version: "" },
      ],
    },
  );
  const choose = await screen.findByRole("button", { name: "选择游戏" });
  await waitFor(() => expect(choose.textContent).toBe("Same game v0.9.5"));
  fireEvent.keyDown(choose, { key: "Enter" });
  expect(
    await screen.findByRole("menuitemradio", { name: "Same game v0.9.5" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("menuitemradio", { name: "Story Episode14" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("menuitemradio", { name: "Unknown version" }),
  ).toBeTruthy();
  fireEvent.click(
    screen.getByRole("menuitemradio", { name: "Same game v1.0" }),
  );
  await waitFor(() => expect(choose.textContent).toBe("Same game v1.0"));
  expect(call).toHaveBeenCalledWith("texts.scope", { game_id: "newer" });
  fireEvent.keyDown(choose, { key: "Enter" });
  fireEvent.click(screen.getByRole("menuitemradio", { name: "当前游戏" }));
  await waitFor(() => expect(choose.textContent).toBe("Same game v1.0"));
});

test("current game selects the homepage game instead of retaining a historical scope", async () => {
  setupWorkbench(
    "saved-game",
    "windows",
    {},
    {
      currentGame: "current-game",
      savedGames: [
        { game_id: "saved-game", title: "Saved game" },
        { game_id: "current-game", title: "Homepage game" },
      ],
    },
  );
  const choose = await screen.findByRole("button", { name: "选择游戏" });
  fireEvent.keyDown(choose, { key: "Enter" });
  const current = await screen.findByRole("menuitemradio", {
    name: "当前游戏",
  });
  expect(current.getAttribute("aria-disabled")).not.toBe("true");
  fireEvent.click(current);
  await waitFor(() => expect(choose.textContent).toBe("Homepage game"));
  expect(call).toHaveBeenCalledWith("texts.scope", { game_id: "current-game" });
  expect(call).toHaveBeenCalledWith(
    "texts.query",
    expect.objectContaining({ game_id: "current-game" }),
    { signal: expect.any(AbortSignal) },
  );
  expect(native.chooseFile).not.toHaveBeenCalled();
});

test("clear cache and delete game have distinct labels, confirmations and operations", async () => {
  setupWorkbench("saved-game");
  const clear = await screen.findByRole("button", { name: "清除翻译" });
  expect(clear.textContent).toBe("清除翻译");
  const remove = screen.getByRole("button", { name: "清理本游戏" });
  expect(remove.querySelector("svg")).toBeTruthy();
  fireEvent.click(clear);
  const clearDialog = await screen.findByRole("dialog", {
    name: "清除翻译缓存",
  });
  expect(within(clearDialog).getByRole("switch", { name: "同时清理名词表" }).getAttribute("aria-checked")).toBe("true");
  expect(within(clearDialog).getByRole("switch", { name: "同时删除人工校对" }).getAttribute("aria-checked")).toBe("false");
  fireEvent.click(within(clearDialog).getByRole("button", { name: "清除" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(call).toHaveBeenCalledWith("texts.clear", { include_manual: false, include_names: true });
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "games.delete"),
  ).toBe(false);
  fireEvent.click(remove);
  const deleteDialog = await screen.findByRole("dialog", {
    name: "清理本游戏",
  });
  fireEvent.click(within(deleteDialog).getByRole("switch", { name: "从游戏库移除" }));
  fireEvent.click(within(deleteDialog).getByRole("button", { name: "删除" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("games.delete", {
      game_id: "saved-game",
      delete_translations: true,
      delete_manual: false,
      delete_characters: true,
      uninstall_hook: true,
      remove_from_library: true,
    }),
  );
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "选择游戏" }).textContent).toBe(
      "选择游戏",
    ),
  );
});

test.each([
  [true, true],
  [false, false],
  [false, true],
])("clear cache forwards glossary=%s and manual=%s independently", async (includeNames, includeManual) => {
  setupWorkbench("saved-game");
  fireEvent.click(await screen.findByRole("button", { name: "清除翻译" }));
  const dialog = await screen.findByRole("dialog", { name: "清除翻译缓存" });
  if (!includeNames)
    fireEvent.click(within(dialog).getByRole("switch", { name: "同时清理名词表" }));
  if (includeManual)
    fireEvent.click(within(dialog).getByRole("switch", { name: "同时删除人工校对" }));
  expect(Boolean(within(dialog).queryByText("包括名词表中的人工修改。"))).toBe(includeNames);
  fireEvent.click(within(dialog).getByRole("button", { name: "清除" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("texts.clear", {
    include_manual: includeManual,
    include_names: includeNames,
  }));
});

test("cleaning up without library removal keeps the workbench game selected", async () => {
  setupWorkbench("saved-game");
  fireEvent.click(await screen.findByRole("button", { name: "清理本游戏" }));
  const dialog = await screen.findByRole("dialog", { name: "清理本游戏" });
  expect(within(dialog).getByRole("switch", { name: "从游戏库移除" }).getAttribute("aria-checked")).toBe("false");
  fireEvent.click(within(dialog).getByRole("button", { name: "删除" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(call).toHaveBeenCalledWith("games.delete", {
    game_id: "saved-game",
    delete_translations: true,
    delete_manual: false,
    delete_characters: true,
    uninstall_hook: true,
    remove_from_library: false,
  });
  expect(screen.getByRole("button", { name: "选择游戏" }).textContent).toBe(
    "Test game",
  );
});

test("full-text scan starts a scan task without a plugin", async () => {
  setupWorkbench("saved-game");
  fireEvent.click(await screen.findByRole("button", { name: "全文扫描" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("tasks.start", {
      kind: "scan",
      options: { current_source: "" },
    }),
  );
});

test("scan cancellation gives immediate feedback and waits for task cleanup", async () => {
  const client = setupWorkbench("saved-game", "windows", {
    kind: "scan",
    state: "running",
    progress: 6000,
    total: 15380,
  });
  const cancel = await screen.findByRole("button", { name: "取消" });
  let acknowledge = () => {};
  const pending = new Promise<void>((resolve) => (acknowledge = resolve));
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "tasks.cancel" ? (pending as never) : handler(method, params),
  );
  fireEvent.click(cancel);
  expect(cancel).toHaveProperty("disabled", true);
  expect(screen.getByText("正在取消… 6000/15380")).toBeTruthy();
  fireEvent.click(cancel);
  expect(
    vi.mocked(call).mock.calls.filter(([method]) => method === "tasks.cancel"),
  ).toHaveLength(1);
  await act(async () => acknowledge());
  expect(cancel).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: "全文扫描" })).toHaveProperty(
    "disabled",
    true,
  );
  act(() =>
    client.setQueryData<InitialState>(
      ["application"],
      (state) =>
        state && {
          ...state,
          task: { ...state.task, state: "cancelled" },
        },
    ),
  );
  await waitFor(() => expect(screen.queryByText(/正在取消/)).toBeNull());
  expect(screen.getByRole("button", { name: "全文扫描" })).toHaveProperty(
    "disabled",
    false,
  );
});

test("failed cancellation shows the error and allows retry", async () => {
  setupWorkbench("saved-game", "windows", { kind: "scan", state: "running" });
  const cancel = await screen.findByRole("button", { name: "取消" });
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "tasks.cancel"
      ? Promise.reject(new Error("Cancel failed"))
      : handler(method, params),
  );
  fireEvent.click(cancel);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Cancel failed",
  );
  expect(cancel).toHaveProperty("disabled", false);
  expect(screen.queryByText(/正在取消/)).toBeNull();
});

test("dismissing a task error hides it until a new task fails, even with the same message", async () => {
  const client = setupWorkbench("saved-game", "windows", {
    kind: "full_translate",
    state: "failed",
    error: "Translation service unavailable",
  });
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "关闭" }));
  expect(screen.queryByRole("alert")).toBeNull();
  act(() =>
    client.setQueryData<InitialState>(
      ["application"],
      (state) => state && { ...state, status: "Updated" },
    ),
  );
  expect(screen.queryByRole("alert")).toBeNull();
  act(() =>
    client.setQueryData<InitialState>(
      ["application"],
      (state) => state && { ...state, task: { ...state.task, id: "new-task" } },
    ),
  );
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Translation service unavailable",
  );
});

test.each([
  ["scan", "", "正在全文扫描…"],
  ["full_translate", "", "正在批量翻译…"],
  ["translate_cached", "", "正在批量翻译…"],
  ["plugin", "", "正在运行插件…"],
  ["scan", "正在启动游戏…", "正在启动游戏…"],
  ["plugin", "正在导出文本…", "正在导出文本…"],
])(
  "%s task shows its own progress label (message: %s)",
  async (kind, message, label) => {
    setupWorkbench("saved-game", "windows", {
      kind,
      state: "running",
      progress: 6000,
      total: 15380,
      message,
    });
    await screen.findByText(`${label} 6000/15380`);
    if (kind !== "plugin") {
      expect(screen.queryByText(/正在运行插件/)).toBeNull();
    }
  },
);

test("failed-only retry uses its own task and is disabled while a task runs", async () => {
  const client = setupWorkbench(
    "saved-game",
    "windows",
    {
      kind: "full_translate",
      state: "completed",
      scope: { game_id: "saved-game", target_lang: "Chinese", generation: 0 },
      translation_stats: { written: 8, skipped: 1, failed: 2, pending: 0 },
    },
    { failureCount: 2 },
  );
  const retry = await screen.findByRole("button", { name: "仅重试失败项" });
  expect(screen.getByRole("status").textContent).toBe(
    "已翻译 8 · 已跳过 1 · 失败 2",
  );
  fireEvent.click(retry);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("tasks.start", {
      kind: "retry_failed",
      options: { current_source: "" },
    }),
  );
  act(() =>
    client.setQueryData<InitialState>(
      ["application"],
      (old) =>
        old && {
          ...old,
          task: {
            ...old.task,
            state: "running",
            kind: "retry_failed",
            message: "正在补译失败项…",
            progress: 1,
            total: 2,
          },
        },
    ),
  );
  await screen.findByText("正在补译失败项… 1/2");
  expect(retry).toHaveProperty("disabled", true);
  act(() =>
    client.setQueryData(["translation-failures", "saved-game", "Chinese"], {
      scope: { game_id: "saved-game", target_lang: "Chinese" },
      count: 0,
    }),
  );
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "仅重试失败项" })).toBeNull(),
  );
});

test("failure counts and task statistics from another scope are not shown", async () => {
  const client = setupWorkbench("saved-game", "windows", {
    scope: { game_id: "another-game", target_lang: "Chinese", generation: 0 },
    translation_stats: { written: 8, skipped: 1, failed: 2, pending: 0 },
  });
  await screen.findByRole("button", { name: "全文扫描" });
  act(() =>
    client.setQueryData(["translation-failures", "saved-game", "Chinese"], {
      scope: { game_id: "another-game", target_lang: "Chinese" },
      count: 2,
    }),
  );
  expect(screen.queryByRole("button", { name: "仅重试失败项" })).toBeNull();
  expect(screen.queryByText(/已翻译 8/)).toBeNull();
});
