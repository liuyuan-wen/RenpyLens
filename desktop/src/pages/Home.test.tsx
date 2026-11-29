// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Home from "./Home";
import { call, subscribe } from "../api";
import { SettingsProvider, useCoreEvents } from "../state";
import type { Provider } from "../domain";
import builtinChannel from "../../../data/plugins/renpylens-channel.builtin/plugin.json";
vi.mock("../api", () => ({
  call: vi.fn(),
  subscribe: vi.fn(),
  native: { chooseFile: vi.fn() },
}));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const onDisconnect = vi.fn(),
  onError = vi.fn();
function Events() {
  useCoreEvents(onDisconnect, onError);
  return null;
}
function setup(gameSelected = false, providers: Provider[] = []) {
  const state = {
    overlay_visible: false,
    game_running: false,
    game_connected: false,
    game: gameSelected
      ? {
          cache_id: "selected-game",
          title: "Selected game",
          engine: "renpy",
          exe_path: "/games/game.exe",
        }
      : null,
    scope: { game_id: "historical-game" },
    capabilities: { platform: "windows", overlay: true, wayland: false },
    runtime: {
      states: { [builtinChannel.id]: "ready", example: "ready" },
      available: { "builtin.channel": { plugin_id: builtinChannel.id, generation: 1 } },
      contributions: {},
    },
    settings: {
      translation_engine: providers[0]?.id ?? "unavailable", target_lang: "zh",
      builtin_model: "model-a", custom_openai_channels: [] as Record<string, string>[],
    },
    providers,
    messages: {
      "desktop.show_overlay": "显示浮窗",
      "desktop.hide_overlay": "隐藏浮窗",
      "main.reset_overlay_position": "重置浮窗位置",
      "main.start_game": "装载 Hook 并启动游戏",
      "main.attach_game": "接入游戏",
      "main.detach_game": "断开接入",
      "main.attaching_game": "正在接入游戏…",
      "main.game_attached": "已接入游戏",
      "main.uninstall_hook": "卸载 Hook",
      "main.select_game_window": "选择游戏窗口接入",
      "main.select_game_window_pending": "请点击已打开的游戏窗口，按 Esc 取消。",
      "main.cancel_window_pick": "取消选择",
      "main.disconnect_game": "断开当前游戏",
      "main.game_details": "游戏详情",
      "workbench.delete_game": "清理本游戏",
      "workbench.delete_game_confirm":
        "删除“{name}”的全部本地记录并卸载 Hook？此操作无法撤销。",
      "workbench.delete_game_options_confirm":
        "清理“{name}”的所选内容。删除的数据无法恢复。",
      "workbench.delete_translations": "删除机翻",
      "workbench.delete_manual": "删除人工校对",
      "workbench.delete_hook": "卸载 Hook",
      "workbench.remove_from_library": "从游戏库移除",
      "workbench.delete_confirm": "删除",
      "common.cancel": "取消",
      "desktop.configure_services": "配置翻译服务",
      "desktop.test": "测试模型连接",
      "desktop.testing": "正在测试…",
      "desktop.test_ok": "连接成功",
      "main.model": "模型",
    },
  };
  const listeners = new Set<Parameters<typeof subscribe>[0]>();
  vi.mocked(subscribe).mockImplementation(async (callback) => {
    listeners.add(callback);
    return () => { listeners.delete(callback); };
  });
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return { ...state } as never;
    if (method === "settings.patch") {
      state.settings = { ...state.settings, ...(params as { fields: Record<string, unknown> }).fields };
      return { values: state.settings } as never;
    }
    if (method === "translation.test") return { milliseconds: 42 } as never;
    if (method === "games.pick_window") return { pid: 0 } as never;
    if (method === "games.start") {
      state.game_running = true;
      return { running: true } as never;
    }
    if (method === "overlay.toggle") {
      state.overlay_visible = !state.overlay_visible;
      return { available: true, visible: state.overlay_visible } as never;
    }
    if (method === "games.disconnect") {
      state.game_connected = false;
      if (!(params as { keep_selected?: boolean } | undefined)?.keep_selected) {
        state.game = null;
        state.game_running = false;
      }
    }
    return {} as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const navigate = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <SettingsProvider>
        <Events />
        <Home navigate={navigate} />
      </SettingsProvider>
    </QueryClientProvider>,
  );
  return {
    state,
    client,
    navigate,
    connection: (connected: boolean) => {
      state.game_connected = connected;
      for (const listener of listeners) listener("game_connection", { connected });
    },
    running: (running: boolean) => {
      state.game_running = running;
      for (const listener of listeners) listener("game_status", { running });
    },
    event: (visible: boolean) => {
      state.overlay_visible = visible;
      for (const listener of listeners) listener("overlay", { visible, passthrough: false });
    },
  };
}

const builtin: Provider = {
  id: "builtin", name: "内置通道", protocol: "builtin", url: "https://model.invalid",
  api_key: "mock-key", model: "model-a", recommended_models: ["model-a", "model-b"],
};

test("window attachment is available without selecting a file and replaces uninstall Hook", async () => {
  setup();
  const button = await screen.findByRole("button", { name: "选择游戏窗口接入" });
  expect(button).toHaveProperty("disabled", false);
  expect(screen.queryByRole("button", { name: "卸载 Hook" })).toBeNull();
  const original = vi.mocked(call).getMockImplementation()!;
  let select!: (value: { pid: number }) => void;
  vi.mocked(call).mockImplementation((method, params) => method === "games.pick_window"
    ? new Promise((resolve) => { select = resolve; }) : original(method, params));
  fireEvent.click(button);
  await screen.findByText("请点击已打开的游戏窗口，按 Esc 取消。");
  expect(screen.getByRole("button", { name: "取消选择" })).toHaveProperty("disabled", false);
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.attach")).toBe(false);
  await act(async () => select({ pid: 4321 }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.attach", { pid: 4321 }));
  await waitFor(() => expect(screen.getByRole("button", { name: "选择游戏窗口接入" })).toHaveProperty("disabled", false));
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.start" || method === "games.uninstall_bridge")).toBe(false);
});

test("cancelled window selection never attaches, including a late selection after cancellation", async () => {
  setup();
  const original = vi.mocked(call).getMockImplementation()!;
  let select!: (value: { pid: number }) => void;
  vi.mocked(call).mockImplementation((method, params) => method === "games.pick_window"
    ? new Promise((resolve) => { select = resolve; }) : original(method, params));
  fireEvent.click(await screen.findByRole("button", { name: "选择游戏窗口接入" }));
  fireEvent.click(await screen.findByRole("button", { name: "取消选择" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.cancel_window_pick"));
  await act(async () => select({ pid: 4321 }));
  await screen.findByRole("button", { name: "选择游戏窗口接入" });
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.attach")).toBe(false);
});

test("Escape cancellation returned by the native picker restores the button without attaching", async () => {
  setup();
  fireEvent.click(await screen.findByRole("button", { name: "选择游戏窗口接入" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.pick_window"));
  await waitFor(() => expect(screen.getByRole("button", { name: "选择游戏窗口接入" })).toHaveProperty("disabled", false));
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.attach")).toBe(false);
});

test("leaving Home cancels the native picker and discards a pending selection", async () => {
  setup();
  const original = vi.mocked(call).getMockImplementation()!;
  let select!: (value: { pid: number }) => void;
  vi.mocked(call).mockImplementation((method, params) => method === "games.pick_window"
    ? new Promise((resolve) => { select = resolve; }) : original(method, params));
  fireEvent.click(await screen.findByRole("button", { name: "选择游戏窗口接入" }));
  await screen.findByRole("button", { name: "取消选择" });
  cleanup();
  expect(call).toHaveBeenCalledWith("games.cancel_window_pick");
  await act(async () => select({ pid: 4321 }));
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.attach")).toBe(false);
});

test("window attach failures are visible and allow retry", async () => {
  setup();
  const original = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "games.pick_window") return { pid: 4321 } as never;
    if (method === "games.attach") throw new Error("该游戏不支持热接入");
    return original(method, params);
  });
  fireEvent.click(await screen.findByRole("button", { name: "选择游戏窗口接入" }));
  await screen.findByText("Error: 该游戏不支持热接入");
  expect(screen.getByRole("button", { name: "选择游戏窗口接入" })).toHaveProperty("disabled", false);
  expect(screen.queryByText("正在接入游戏…")).toBeNull();
  expect(screen.queryByText("已接入游戏")).toBeNull();
});

test("selecting the current game shows connection progress and completion", async () => {
  const { state } = setup(true);
  state.game_running = true;
  const original = vi.mocked(call).getMockImplementation()!;
  let connected!: () => void;
  vi.mocked(call).mockImplementation((method, params) => {
    if (method === "games.pick_window") return Promise.resolve({ pid: 4321 }) as never;
    if (method === "games.attach") return new Promise((resolve) => {
      connected = () => resolve({ running: true } as never);
    });
    return original(method, params);
  });
  fireEvent.click(await screen.findByRole("button", { name: "选择游戏窗口接入" }));
  const progress = await screen.findByRole("button", { name: "正在接入游戏…" });
  expect(progress).toHaveProperty("disabled", true);
  expect(screen.getByRole("status").textContent).toBe("正在接入游戏…");
  await act(async () => connected());
  await screen.findByText("已接入游戏");
  expect(screen.getByRole("button", { name: "选择游戏窗口接入" })).toHaveProperty("disabled", false);
  expect(state.game?.cache_id).toBe("selected-game");
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.select" || method === "games.start")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "断开当前游戏" }));
  await waitFor(() => expect(screen.queryByText("已接入游戏")).toBeNull());
});

test("running games can be attached from home, with pending clicks disabled and errors visible", async () => {
  const { state, client } = setup(true);
  await screen.findByRole("button", { name: "装载 Hook 并启动游戏" });
  act(() => {
    state.game_running = true;
    client.setQueryData(["application"], { ...state });
  });
  const attach = await screen.findByRole("button", { name: "接入游戏" });
  expect(attach).toHaveProperty("disabled", false);
  const original = vi.mocked(call).getMockImplementation()!;
  let reject!: (reason: Error) => void;
  vi.mocked(call).mockImplementation((method, params) => method === "games.start"
    ? new Promise((_, fail) => { reject = fail; }) : original(method, params));
  fireEvent.click(attach);
  await waitFor(() => expect(attach).toHaveProperty("disabled", true));
  fireEvent.click(attach);
  await act(async () => reject(new Error("接入失败")));
  await screen.findByText("Error: 接入失败");
  expect(attach).toHaveProperty("disabled", false);
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "games.start")).toHaveLength(1);
});

test("the primary action follows launch, connection, detach and reattachment", async () => {
  const { state, connection, running } = setup(true);
  fireEvent.click(await screen.findByRole("button", { name: "装载 Hook 并启动游戏" }));
  await screen.findByRole("button", { name: "接入游戏" });
  act(() => connection(true));
  fireEvent.click(await screen.findByRole("button", { name: "断开接入" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("games.disconnect", { keep_selected: true }));
  await screen.findByRole("button", { name: "接入游戏" });
  expect(state.game?.cache_id).toBe("selected-game");
  expect(state.game_running).toBe(true);
  expect(state.game_connected).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "接入游戏" }));
  await waitFor(() => expect(vi.mocked(call).mock.calls.filter(([method]) => method === "games.start")).toHaveLength(2));
  act(() => connection(true));
  await screen.findByRole("button", { name: "断开接入" });
  act(() => running(false));
  await screen.findByRole("button", { name: "装载 Hook 并启动游戏" });
});

test("a restored connected snapshot can detach, and a failed detach keeps the connection action", async () => {
  const { state, client } = setup(true);
  await screen.findByRole("button", { name: "装载 Hook 并启动游戏" });
  act(() => {
    state.game_running = state.game_connected = true;
    client.setQueryData(["application"], { ...state });
  });
  const original = vi.mocked(call).getMockImplementation()!;
  let reject!: (reason: Error) => void;
  vi.mocked(call).mockImplementation((method, params) => method === "games.disconnect"
    ? new Promise((_, fail) => { reject = fail; }) : original(method, params));
  const detach = await screen.findByRole("button", { name: "断开接入" });
  fireEvent.click(detach);
  await waitFor(() => expect(detach).toHaveProperty("disabled", true));
  fireEvent.click(detach);
  await act(async () => reject(new Error("断开失败")));
  await screen.findByText("Error: 断开失败");
  expect(detach).toHaveProperty("disabled", false);
  expect(state.game_connected).toBe(true);
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "games.disconnect")).toHaveLength(1);
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.start")).toBe(false);
});

test("home model tests use the chosen model and follow engine changes without retaining old results", async () => {
  const custom = { ...builtin, id: "custom-channel", name: "自定义服务", protocol: "openai" };
  const { state, client } = setup(false, [builtin, custom]);
  await screen.findByRole("button", { name: "测试模型连接" });
  fireEvent.keyDown(screen.getByRole("button", { name: "模型" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitemradio", { name: "model-b" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "模型" }).textContent).toContain("model-b"));
  fireEvent.click(screen.getByRole("button", { name: "测试模型连接" }));
  await screen.findByText("连接成功 · 42 ms");
  expect(state.settings.builtin_model).toBe("model-b");
  expect(call).toHaveBeenCalledWith("translation.test", { provider_id: "builtin" });
  const save = vi.mocked(call).mock.calls.findIndex(([method]) => method === "settings.patch");
  const probe = vi.mocked(call).mock.calls.findIndex(([method]) => method === "translation.test");
  expect(probe).toBeGreaterThan(save);

  act(() => {
    state.settings = { ...state.settings, translation_engine: custom.id,
      custom_openai_channels: [{ id: custom.id, name: custom.name, model: "model-a", url: custom.url, api_key: "mock-key" }] };
    client.setQueryData(["application"], { ...state });
  });
  await waitFor(() => expect(screen.queryByText("连接成功 · 42 ms")).toBeNull());
  fireEvent.keyDown(screen.getByRole("button", { name: "模型" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitemradio", { name: "model-b" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "模型" }).textContent).toContain("model-b"));
  fireEvent.click(screen.getByRole("button", { name: "测试模型连接" }));
  await screen.findByText("连接成功 · 42 ms");
  expect(call).toHaveBeenLastCalledWith("translation.test", { provider_id: custom.id });
  expect(state.settings.custom_openai_channels[0].model).toBe("model-b");
  fireEvent.keyDown(screen.getByRole("button", { name: "模型" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitemradio", { name: "model-a" }));
  await waitFor(() => expect(screen.queryByText("连接成功 · 42 ms")).toBeNull());
});

test("home model tests disable repeated requests, report failures and reject unavailable or plugin engines", async () => {
  const { state, client } = setup(false, [builtin]);
  let fail: (error: Error) => void = () => {};
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) => method === "translation.test"
    ? new Promise((_, reject) => { fail = reject; }) : handler(method, params));
  const button = await screen.findByRole("button", { name: "测试模型连接" });
  fireEvent.click(button);
  await waitFor(() => expect(button).toHaveProperty("disabled", true));
  fireEvent.click(button);
  await waitFor(() => expect(call).toHaveBeenCalledWith("translation.test", { provider_id: "builtin" }));
  await act(async () => fail(new Error("模型不可用")));
  const status = screen.getByRole("status");
  expect(status.textContent).toBe("模型不可用");
  expect(status.getAttribute("data-state")).toBe("error");
  expect(status.getAttribute("title")).toBe("模型不可用");
  expect(button).toHaveProperty("disabled", false);
  for (const engine of ["missing", "plugin:example:translator"]) {
    act(() => client.setQueryData(["application"], { ...state,
      settings: { ...state.settings, translation_engine: engine },
      providers: [...state.providers, { ...builtin, id: "plugin:example:translator", protocol: "plugin" }],
    }));
    await waitFor(() => expect(screen.getByRole("button", { name: "测试模型连接" })).toHaveProperty("disabled", true));
  }
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "translation.test")).toHaveLength(1);
});

test("a stopped builtin channel removes its connection action without submitting a probe", async () => {
  const { state, client } = setup(false, [builtin]);
  await screen.findByRole("button", { name: "测试模型连接" });
  act(() => client.setQueryData(["application"], { ...state,
    runtime: { ...state.runtime, states: { ...state.runtime.states, [builtinChannel.id]: "stopped" } },
  }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "测试模型连接" })).toBeNull());
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "translation.test")).toBe(false);
});

test("overlay button follows confirmed visibility after each click", async () => {
  setup();
  const show = await screen.findByRole("button", { name: "显示浮窗" });
  expect(show.querySelector(".lucide-eye")).not.toBeNull();
  fireEvent.click(show);
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "隐藏浮窗" })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  const hide = screen.getByRole("button", { name: "隐藏浮窗" });
  expect(hide.querySelector(".lucide-eye-off")).not.toBeNull();
  fireEvent.click(hide);
  await screen.findByRole("button", { name: "显示浮窗" });
  expect(
    vi
      .mocked(call)
      .mock.calls.filter(([method]) => method === "overlay.toggle"),
  ).toHaveLength(2);
});

test("home resets the overlay position without toggling its visibility", async () => {
  const { event } = setup();
  await screen.findByRole("button", { name: "显示浮窗" });
  act(() => event(true));
  await screen.findByRole("button", { name: "隐藏浮窗" });
  fireEvent.click(screen.getByRole("button", { name: "重置浮窗位置" }));
  await waitFor(() => {
    expect(vi.mocked(call).mock.calls.filter(([method]) => method === "overlay.reset"))
      .toEqual([["overlay.reset"]]);
    expect(screen.getByRole("button", { name: "隐藏浮窗" })).toHaveProperty("disabled", false);
  });
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "overlay.toggle")).toBe(false);
});

test("automatic show, context-menu hide and process exit update the button", async () => {
  const harness = setup();
  await screen.findByRole("button", { name: "显示浮窗" });
  act(() => harness.event(true));
  await screen.findByRole("button", { name: "隐藏浮窗" });
  act(() => harness.event(false));
  await screen.findByRole("button", { name: "显示浮窗" });
  expect(
    vi
      .mocked(call)
      .mock.calls.filter(([method]) => method === "overlay.toggle"),
  ).toHaveLength(0);
});

test("native file drags highlight the game picker and leaving, dropping or losing focus clears it", async () => {
  setup();
  const picker = await screen.findByRole("button", { name: "file.choose_game" });
  const drag = (active: boolean) =>
    act(() => {
      window.dispatchEvent(
        new CustomEvent("renpylens-game-drag", { detail: active }),
      );
    });
  expect(picker.dataset.dragging).toBe("false");
  drag(true);
  expect(picker.dataset.dragging).toBe("true");
  // The native bridge emits false for both leave and drop events.
  drag(false);
  expect(picker.dataset.dragging).toBe("false");
  drag(true);
  act(() => window.dispatchEvent(new Event("blur")));
  expect(picker.dataset.dragging).toBe("false");
  drag(true);
  drag(false);
  expect(picker.dataset.dragging).toBe("false");
  expect(call).not.toHaveBeenCalledWith("games.select", expect.anything());
});

test("pending clicks are disabled and failures do not claim the overlay is visible", async () => {
  setup();
  await screen.findByRole("button", { name: "显示浮窗" });
  let reject: (error: Error) => void = () => {};
  vi.mocked(call).mockReturnValueOnce(
    new Promise((_, fail) => {
      reject = fail;
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "显示浮窗" }));
  expect(screen.getByRole("button", { name: "显示浮窗" })).toHaveProperty(
    "disabled",
    true,
  );
  await act(async () => reject(new Error("Overlay unavailable")));
  expect(
    screen.getByText("Overlay unavailable", { exact: false }),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "显示浮窗" })).toHaveProperty(
    "disabled",
    false,
  );
});

test("disconnect is icon-only, immediate and resets Home without opening cleanup", async () => {
  const { state } = setup(true);
  const disconnect = await screen.findByRole("button", { name: "断开当前游戏" });
  expect(disconnect.textContent).toBe("");
  expect(disconnect.getAttribute("title")).toBe("断开当前游戏");
  expect(screen.queryByRole("button", { name: "清理本游戏" })).toBeNull();
  fireEvent.click(disconnect);
  await waitFor(() => expect(state.game).toBeNull());
  await waitFor(() => expect(disconnect).toHaveProperty("disabled", true));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(call).toHaveBeenCalledWith("games.disconnect");
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "games.delete")).toBe(false);
  expect(screen.getByRole("button", { name: "游戏详情" })).toHaveProperty("disabled", true);
});

test("game details opens the selected game's library page and precedes disconnect", async () => {
  const { navigate } = setup(true);
  const details = await screen.findByRole("button", { name: "游戏详情" });
  expect(details.nextElementSibling).toBe(screen.getByRole("button", { name: "断开当前游戏" }));
  fireEvent.click(details);
  expect(navigate).toHaveBeenCalledWith("library", { gameId: "selected-game" });
  expect(call).not.toHaveBeenCalledWith("games.activate", expect.anything());
});

test("disconnect and details are unavailable without a selected game", async () => {
  setup();
  expect(await screen.findByRole("button", { name: "游戏详情" })).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: "断开当前游戏" })).toHaveProperty("disabled", true);
});

test("disconnect disables pending clicks and shows failures with a retry", async () => {
  const { state } = setup(true);
  const disconnect = await screen.findByRole("button", { name: "断开当前游戏" });
  const original = vi.mocked(call).getMockImplementation()!;
  let reject!: (error: Error) => void;
  vi.mocked(call).mockImplementationOnce(() => new Promise((_, fail) => { reject = fail; }));
  fireEvent.click(disconnect);
  expect(disconnect).toHaveProperty("disabled", true);
  fireEvent.click(disconnect);
  await act(async () => reject(new Error("断开失败")));
  expect(screen.getByRole("alert").textContent).toContain("断开失败");
  expect(state.game?.cache_id).toBe("selected-game");
  expect(disconnect).toHaveProperty("disabled", false);
  vi.mocked(call).mockImplementation(original);
  fireEvent.click(disconnect);
  await waitFor(() => expect(disconnect).toHaveProperty("disabled", true));
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "games.disconnect")).toHaveLength(2);
});
