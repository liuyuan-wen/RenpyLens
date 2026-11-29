// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { call, native } from "./api";
import { SettingsProvider, useSettings } from "./state";
import { useDesktopClose } from "./useDesktopClose";
import type { InitialState, TextEntry } from "./domain";
import messages from "../../assets/locales/zh_CN.json";

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return {
    ...actual,
    call: vi.fn(),
    native: { ...actual.native, window: vi.fn() },
  };
});
let close: ReturnType<typeof useDesktopClose>;
let settings: ReturnType<typeof useSettings>;
let state: InitialState;
let query: QueryClient;
const notify = vi.fn();
const flushWorkbench = vi.fn<() => Promise<boolean>>();
let stored: { selected: TextEntry; draft: string } | null;
const entry: TextEntry = {
  id: "entry",
  game_id: "game",
  target_lang: "Chinese",
  source: "Hello",
  translation: "你好",
  version: "3",
  speaker: "",
  entry_type: "dialogue",
  character_id: "",
  is_manual: true,
};

beforeEach(() => {
  vi.clearAllMocks();
  HTMLElement.prototype.scrollIntoView = vi.fn();
  stored = null;
  state = {
    settings: { close_action: "ask", ui_theme: "dark" },
    messages,
    task: { state: "idle" },
  } as unknown as InitialState;
  flushWorkbench.mockResolvedValue(true);
  vi.mocked(native.window).mockImplementation(async (action) => {
    if (action === "tray_status") return { available: true, error: "" };
    if (action === "workbench_ready") return stored;
    return null;
  });
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "settings.patch") {
      const fields = (params as { fields: Record<string, unknown> }).fields;
      state = { ...state, settings: { ...state.settings, ...fields } };
      return { values: state.settings };
    }
    if (method === "texts.save")
      return { ...entry, translation: stored!.draft, version: "4" };
    return null;
  });
});
afterEach(() => {
  cleanup();
  query?.clear();
});

function setup({
  separate = false,
  disconnected = false,
  noCore = false,
} = {}) {
  query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (!noCore) query.setQueryData(["application"], state);
  else vi.mocked(call).mockRejectedValue(new Error("Core unavailable"));
  function Harness() {
    settings = useSettings();
    close = useDesktopClose({
      separate,
      disconnected,
      workbenchFlush: { current: flushWorkbench },
      notify,
    });
    return (
      <>
        {close.dialogs}
        <div data-testid="settings-error">{settings.error}</div>
      </>
    );
  }
  render(
    <QueryClientProvider client={query}>
      <SettingsProvider>
        <Harness />
      </SettingsProvider>
    </QueryClientProvider>,
  );
}
const request = (intent: "close" | "quit" | "replace" = "close") =>
  act(() => close.requestClose(intent));
const confirm = () =>
  act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "确定" }));
  });
const selectQuit = async () => {
  fireEvent.keyDown(screen.getByRole("combobox", { name: "窗口关闭行为" }), {
    key: "ArrowDown",
  });
  fireEvent.click(await screen.findByRole("option", { name: "完全退出" }));
};

test("first close defaults to tray without remembering; cancelling and Esc leave everything running", async () => {
  setup();
  await request();
  expect(
    screen.getByRole("combobox", { name: "窗口关闭行为" }).textContent,
  ).toContain("关闭到托盘");
  expect(screen.getByRole("checkbox")).toHaveProperty("checked", false);
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "取消" })),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  await request();
  await act(async () =>
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" }),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(call).not.toHaveBeenCalled();
  expect(native.window).not.toHaveBeenCalled();
});

test("tray selection saves first, hides only main, does not save an unchecked choice, and asks again", async () => {
  setup();
  await request();
  await confirm();
  expect(flushWorkbench).toHaveBeenCalledOnce();
  expect(native.window).toHaveBeenCalledWith("hide_main");
  expect(call).not.toHaveBeenCalledWith("shutdown");
  expect(call).not.toHaveBeenCalledWith("settings.patch", expect.anything());
  expect(native.window).not.toHaveBeenCalledWith("dock_workbench");
  expect(native.window).not.toHaveBeenCalledWith("quit");
  await request();
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
});

test.each(["tray", "quit"] as const)(
  "remembered %s is persisted before action and restored in another window lifecycle",
  async (action) => {
    setup();
    await request();
    if (action === "quit") await selectQuit();
    fireEvent.click(screen.getByRole("checkbox"));
    await confirm();
    expect(call).toHaveBeenCalledWith("settings.patch", {
      fields: { close_action: action },
    });
    const patchIndex = vi.mocked(call).mock.invocationCallOrder[0];
    const nativeCall = vi
      .mocked(native.window)
      .mock.calls.findIndex(
        ([name]) => name === (action === "tray" ? "hide_main" : "quit"),
      );
    expect(
      vi.mocked(native.window).mock.invocationCallOrder[nativeCall],
    ).toBeGreaterThan(patchIndex);
    expect(
      query.getQueryData<InitialState>(["application"])!.settings.close_action,
    ).toBe(action);
    cleanup();
    setup();
    await request();
    expect(screen.queryByRole("dialog")).toBeNull();
  },
);

test("saving the remembered choice fails without hiding, quitting or losing the choice", async () => {
  setup();
  await request();
  fireEvent.click(screen.getByRole("checkbox"));
  vi.mocked(call).mockRejectedValueOnce(new Error("Disk is full"));
  await confirm();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("Disk is full");
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
  expect(native.window).not.toHaveBeenCalledWith("quit");
  expect(screen.getByRole("checkbox")).toHaveProperty("checked", true);
});

test("cancelling after a failed remember save cannot persist the cancelled choice in a later settings save", async () => {
  setup();
  await request();
  fireEvent.click(screen.getByRole("checkbox"));
  vi.mocked(call).mockRejectedValueOnce(new Error("Disk is full"));
  await confirm();
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  await act(async () => {
    settings.patch("ui_theme", "light");
    await settings.flush();
  });
  expect(
    query.getQueryData<InitialState>(["application"])!.settings.close_action,
  ).toBe("ask");
  expect(
    vi
      .mocked(call)
      .mock.calls.filter(
        ([method, params]) =>
          method === "settings.patch" &&
          "close_action" in
            (params as { fields: Record<string, unknown> }).fields,
      ),
  ).toHaveLength(1);
});

test("pending application-setting changes are flushed before selecting the closing policy", async () => {
  setup();
  act(() => settings.patch("close_action", "tray"));
  await request();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(native.window).toHaveBeenCalledWith("hide_main");
});

test("tray policy continues a running task without asking about cancellation", async () => {
  state.settings.close_action = "tray";
  state.task.state = "running";
  setup();
  await request();
  expect(native.window).toHaveBeenCalledWith("hide_main");
  expect(call).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("workbench or settings save failure prevents hiding", async () => {
  state.settings.close_action = "tray";
  setup();
  flushWorkbench.mockResolvedValueOnce(false);
  await request();
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
  act(() => settings.patch("target_lang", "French"));
  vi.mocked(call).mockRejectedValueOnce(new Error("Write failed"));
  await request();
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
  expect(screen.getByTestId("settings-error").textContent).toContain(
    "Write failed",
  );
});

test("a failed workbench save explains the failure inside the close-choice dialog", async () => {
  setup();
  await request();
  flushWorkbench.mockResolvedValueOnce(false);
  await confirm();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("更改尚未保存");
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
});

test("tray initialization failure leaves main visible and explains how to quit", async () => {
  state.settings.close_action = "tray";
  setup();
  vi.mocked(native.window).mockImplementation(async (action) =>
    action === "tray_status" ? { available: false, error: "Unavailable" } : null,
  );
  await request();
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
  expect(native.window).toHaveBeenCalledWith("show_main");
  expect(notify).toHaveBeenCalledWith(
    expect.stringContaining("系统托盘不可用"),
  );
});

test("explicit tray quit bypasses saved tray policy but restores main for task confirmation", async () => {
  state.settings.close_action = "tray";
  state.task.state = "running";
  setup();
  await request("quit");
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(native.window).toHaveBeenCalledWith("show_main");
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(call).not.toHaveBeenCalledWith("shutdown");
  await request("quit");
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "完全退出" })),
  );
  expect(call).toHaveBeenCalledWith("shutdown");
  expect(native.window).toHaveBeenCalledWith("quit");
});

test("duplicate close and quit requests neither duplicate dialogs nor repeat shutdown", async () => {
  setup();
  await act(async () => {
    await Promise.all([close.requestClose(), close.requestClose()]);
  });
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  await act(async () => {
    await Promise.all([close.requestClose("quit"), close.requestClose("quit")]);
  });
  expect(
    vi.mocked(call).mock.calls.filter(([method]) => method === "shutdown"),
  ).toHaveLength(1);
  expect(
    vi.mocked(native.window).mock.calls.filter(([method]) => method === "quit"),
  ).toHaveLength(1);
});

test("separate workbench close docks with no tray question", async () => {
  setup({ separate: true });
  await request();
  expect(native.window).toHaveBeenCalledWith("dock_workbench");
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
  expect(call).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("docking waits for the detached editor to finish saving and a failed save keeps it open", async () => {
  setup({ separate: true });
  let finishSave!: (saved: boolean) => void;
  flushWorkbench.mockImplementationOnce(() => new Promise((resolve) => { finishSave = resolve; }));
  let pending!: Promise<void>;
  act(() => { pending = close.requestClose(); });
  expect(native.window).not.toHaveBeenCalledWith("dock_workbench");
  await act(async () => { finishSave(false); await pending; });
  expect(native.window).not.toHaveBeenCalledWith("dock_workbench");

  await request();
  expect(native.window).toHaveBeenCalledWith("dock_workbench");
});

test("instance replacement bypasses the tray policy and keeps the session-transfer flow", async () => {
  state.settings.close_action = "tray";
  setup();
  await request("replace");
  expect(call).toHaveBeenCalledWith("instance.prepare", { view: {} });
  expect(native.window).toHaveBeenCalledWith("replace");
  expect(call).not.toHaveBeenCalledWith("shutdown");
});

test("detached unsaved translation can be saved before full quit", async () => {
  setup();
  stored = { selected: entry, draft: "您好" };
  await request("quit");
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "保存译文" })),
  );
  expect(call).toHaveBeenCalledWith("texts.save", {
    game_id: "game",
    target_lang: "Chinese",
    id: "entry",
    source: "Hello",
    translation: "您好",
    expected_version: "3",
  });
  expect(call).toHaveBeenCalledWith("shutdown");
});

test("core disconnect keeps dirty settings visible on tray close but allows confirmed full exit", async () => {
  state.settings.close_action = "tray";
  setup({ disconnected: true });
  act(() => settings.patch("target_lang", "French"));
  await request();
  expect(native.window).not.toHaveBeenCalledWith("hide_main");
  await request("quit");
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "完全退出" })),
  );
  expect(call).not.toHaveBeenCalledWith("shutdown");
  expect(native.window).toHaveBeenCalledWith("quit");
});

test("core startup failure still permits close choices and explicit exit", async () => {
  setup({ noCore: true });
  await waitFor(() => expect(call).toHaveBeenCalledWith("state.get"));
  await request();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByRole("checkbox")).toHaveProperty("disabled", true);
  await request("quit");
  expect(native.window).toHaveBeenCalledWith("quit");
  expect(call).not.toHaveBeenCalledWith("shutdown");
});

test("choosing quit without remembering leaves the saved policy unchanged", async () => {
  setup();
  await request();
  fireEvent.keyDown(screen.getByRole("combobox", { name: "窗口关闭行为" }), {
    key: "ArrowDown",
  });
  fireEvent.keyDown(await screen.findByRole("option", { name: "完全退出" }), {
    key: "Enter",
  });
  expect(
    screen.getByRole("combobox", { name: "窗口关闭行为" }).textContent,
  ).toContain("完全退出");
  await confirm();
  expect(call).toHaveBeenCalledWith("shutdown");
  expect(call).not.toHaveBeenCalledWith("settings.patch", expect.anything());
  expect(
    query.getQueryData<InitialState>(["application"])!.settings.close_action,
  ).toBe("ask");
});

test("remembered checkbox is reset after cancelling, including when another choice was selected", async () => {
  setup();
  await request();
  await selectQuit();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  await request();
  expect(screen.getByRole("checkbox")).toHaveProperty("checked", false);
  expect(
    screen.getByRole("combobox", { name: "窗口关闭行为" }).textContent,
  ).toContain("关闭到托盘");
  expect(call).not.toHaveBeenCalled();
});

test("translation save conflicts keep the confirmation and draft available without exiting", async () => {
  setup();
  stored = { selected: entry, draft: "Unsaved draft" };
  await request("quit");
  vi.mocked(call).mockRejectedValueOnce(new Error("Version conflict"));
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "保存译文" })),
  );
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("Version conflict");
  expect(call).not.toHaveBeenCalledWith("shutdown");
  expect(native.window).not.toHaveBeenCalledWith("quit");
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(stored.draft).toBe("Unsaved draft");
});

test("replacement transfers a saved detached draft and does not run regular shutdown", async () => {
  setup();
  stored = { selected: entry, draft: "New translation" };
  await request("replace");
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "保存译文" })),
  );
  expect(call).toHaveBeenCalledWith("instance.prepare", {
    view: {
      selected: { ...entry, translation: "New translation", version: "4" },
      draft: "New translation",
    },
  });
  expect(native.window).toHaveBeenCalledWith("replace");
  expect(call).not.toHaveBeenCalledWith("shutdown");
});
