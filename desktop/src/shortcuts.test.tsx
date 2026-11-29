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
import { UiProvider } from "@renpylens/ui";
import { useState, type ReactNode } from "react";
import { call, native } from "./api";
import { SettingsProvider, useCoreEvents } from "./state";
import { subscribe } from "./api";
import {
  ShortcutProvider,
  eventShortcut,
  formatShortcut,
  shortcutConflicts,
  shortcutDefinitions,
  useShortcutHandlers,
  useShortcutTitle,
} from "./shortcuts";
import ShortcutSettings, {
  ShortcutRecorder,
} from "./components/ShortcutSettings";
import messages from "../../assets/locales/en_US.json";
import type { InitialState, Plugin } from "./domain";

vi.mock("./api", () => ({
  call: vi.fn(),
  native: { window: vi.fn(async (action) => action === "shortcut_status" ? {} : null) },
  subscribe: vi.fn(async () => () => {}),
}));
vi.mock("@tauri-apps/api/core", () => ({ isTauri: () => true }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const definitions = [
  {
    id: "goto_application",
    scope: "application",
    group: "application",
    allow_in_input: true,
  },
  {
    id: "application_search",
    scope: "application",
    group: "application",
    allow_in_input: true,
  },
  {
    id: "application_save",
    scope: "application",
    group: "application",
    allow_in_input: true,
  },
  {
    id: "workbench_edit",
    scope: "workbench_texts",
    group: "workbench",
    allow_in_input: true,
  },
  {
    id: "toggle_overlay",
    scope: "native",
    group: "overlay",
    allow_in_input: false,
  },
].map((action) => ({
  ...action,
  default: "",
  conflicts_with: [
    "goto_application",
    "application_search",
    "application_save",
    "workbench_edit",
    "toggle_overlay",
  ].filter((id) => id !== action.id),
}));
const bindings = {
  goto_application: "Ctrl+,",
  application_search: "Ctrl+F",
  application_save: "Ctrl+S",
  workbench_edit: "F2",
  toggle_overlay: "Ctrl+Alt+T",
};
function setup(
  children: ReactNode,
  platform = "windows",
  overrides: Partial<InitialState> = {},
  plugins: Pick<Plugin, "id" | "name" | "ui">[] = [],
) {
  const state = {
    messages,
    capabilities: { platform },
    settings: { shortcuts: { ...bindings } },
    shortcut_defaults: { ...bindings },
    shortcut_actions: definitions.map((action)=>({...action,default:bindings[action.id as keyof typeof bindings]})),
    ...overrides,
  } as unknown as InitialState;
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(["application"], state);
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "plugins.list") return plugins as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    return state as never;
  });
  const errors = vi.fn();
  return {
    client,
    state,
    errors,
    ...render(
      <QueryClientProvider client={client}>
        <UiProvider text={(key) => key}>
          <SettingsProvider>
            <ShortcutProvider onError={errors}>{children}</ShortcutProvider>
          </SettingsProvider>
        </UiProvider>
      </QueryClientProvider>,
    ),
  };
}

test("portable key names include arrows, comma and macOS modifiers", () => {
  const key = {
    key: ",",
    ctrlKey: true,
    metaKey: false,
    altKey: false,
    shiftKey: false,
  };
  expect(eventShortcut(key)).toBe("Ctrl+,");
  expect(eventShortcut({ ...key, key: "ArrowDown", altKey: true })).toBe(
    "Ctrl+Alt+Down",
  );
  expect(
    eventShortcut(
      { ...key, key: "Enter", ctrlKey: false, metaKey: true },
      true,
    ),
  ).toBe("Ctrl+Enter");
  expect(eventShortcut({ ...key, key: "Enter" }, true)).toBe("Meta+Enter");
  expect(eventShortcut({ ...key, key: "Shift" })).toBe("");
  expect(eventShortcut({ ...key, key: "+", shiftKey: true })).toBe(
    "Ctrl+Shift+=",
  );
  expect(formatShortcut("Meta+Ctrl+Alt+Shift+Up", true)).toBe("⌃⌘⌥⇧Up");
});

test("one dispatcher handles active pages and ignores composition, modals, ordinary typing and repeats", async () => {
  const save = vi.fn(),
    choose = vi.fn(),
    home = vi.fn(),
    overlay = vi.fn();
  function Page({ enabled = true }) {
    const title = useShortcutTitle();
    useShortcutHandlers({
      application_save: { run: save },
      workbench_edit: { enabled, run: choose },
      goto_application: { run: home },
      toggle_overlay: { run: overlay },
    });
    return (
      <input
        aria-label="draft"
        title={`${title("application_save")} ${title("workbench_edit")}`}
      />
    );
  }
  const { client } = setup(<Page />);
  const input = screen.getByLabelText("draft");
  fireEvent.keyDown(window, { key: "s", ctrlKey: true, isComposing: true });
  fireEvent.keyDown(window, { key: "s", ctrlKey: true, keyCode: 229 });
  fireEvent.keyDown(window, { key: "s", ctrlKey: true, repeat: true });
  const dialog = document.createElement("div");
  dialog.setAttribute("role", "dialog");
  document.body.append(dialog);
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  dialog.remove();
  fireEvent.keyDown(window, { key: "t", ctrlKey: true, altKey: true });
  expect(save).not.toHaveBeenCalled();
  expect(choose).not.toHaveBeenCalled();
  expect(overlay).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "s", ctrlKey: true });
  fireEvent.keyDown(input, { key: ",", ctrlKey: true });
  fireEvent.keyDown(window, { key: "F2" });
  await waitFor(() => {
    expect(save).toHaveBeenCalledOnce();
    expect(home).toHaveBeenCalledOnce();
    expect(choose).toHaveBeenCalledOnce();
  });
  act(() =>
    client.setQueryData<InitialState>(["application"], (old) => ({
      ...old!,
      settings: {
        ...old!.settings,
        shortcuts: { ...bindings, workbench_edit: "F8" },
      },
    })),
  );
  await waitFor(() => expect(input.getAttribute("title")).toContain("(F8)"));
  fireEvent.keyDown(window, { key: "F2" });
  fireEvent.keyDown(window, { key: "F8" });
  await waitFor(() => expect(choose).toHaveBeenCalledTimes(2));
  act(() =>
    client.setQueryData<InitialState>(["application"], (old) => ({
      ...old!,
      settings: {
        ...old!.settings,
        shortcuts: { ...bindings, application_save: "S" },
      },
    })),
  );
  await waitFor(() => expect(input.getAttribute("title")).toContain("(S)"));
  fireEvent.keyDown(input, { key: "s" });
  fireEvent.keyDown(input, { key: "S", shiftKey: true });
  await act(async () => {});
  expect(save).toHaveBeenCalledOnce();
  fireEvent.keyDown(window, { key: "s" });
  await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
});

test("disabled and unmounted handlers stop dispatching; in-flight commands cannot run twice", async () => {
  let finish!: () => void;
  const run = vi.fn(
    () =>
      new Promise<void>((resolve) => {
        finish = resolve;
      }),
  );
  function Page() {
    const [enabled, setEnabled] = useState(true);
    useShortcutHandlers({ application_save: { enabled, run } });
    return <button onClick={() => setEnabled(false)}>Disable</button>;
  }
  const { unmount } = setup(<Page />);
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  await waitFor(() => expect(run).toHaveBeenCalledOnce());
  await act(async () => finish());
  fireEvent.click(screen.getByText("Disable"));
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  unmount();
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  expect(run).toHaveBeenCalledOnce();
});

test("macOS application shortcuts use Command", async () => {
  const save = vi.fn();
  function Page() {
    useShortcutHandlers({ application_save: { run: save } });
    return null;
  }
  setup(<Page />, "macos");
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  fireEvent.keyDown(window, { key: "s", metaKey: true });
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
});

test("recording suspends native keys, Esc cancels, blur restores, and comma and arrows are recorded", async () => {
  const change = vi.fn();
  setup(
    <ShortcutRecorder
      label="Action"
      value="Ctrl+S"
      defaultValue="Ctrl+S"
      portableMac={false}
      onChange={change}
    />,
  );
  const input = screen.getByLabelText("Action");
  await act(async () => input.focus());
  expect(native.window).toHaveBeenLastCalledWith("shortcut_capture", true);
  fireEvent.keyDown(input, { key: "Escape" });
  await waitFor(() =>
    expect(native.window).toHaveBeenLastCalledWith("shortcut_capture", false),
  );
  expect(change).not.toHaveBeenCalled();
  await act(async () => input.focus());
  fireEvent.keyDown(input, { key: ",", ctrlKey: true });
  await waitFor(() => expect(change).toHaveBeenLastCalledWith("Ctrl+,"));
  await act(async () => input.focus());
  fireEvent.keyDown(input, { key: "ArrowUp", altKey: true });
  await waitFor(() => expect(change).toHaveBeenLastCalledWith("Alt+Up"));
  await act(async () => input.focus());
  fireEvent(window, new Event("blur"));
  await waitFor(() =>
    expect(native.window).toHaveBeenLastCalledWith("shortcut_capture", false),
  );
  expect(document.activeElement).not.toBe(input);
});

test("settings search, single clear and restore defaults persist through the existing settings service", async () => {
  const { state } = setup(<ShortcutSettings />);
  const search = screen.getByRole("textbox", {
    name: "Search actions or shortcuts",
  });
  fireEvent.keyDown(window, { key: "f", ctrlKey: true });
  await waitFor(() => expect(document.activeElement).toBe(search));
  fireEvent.change(search, { target: { value: "Focus translation" } });
  expect(
    screen.queryByRole("textbox", { name: "Save pending changes" }),
  ).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "Focus translation editor · Clear" }),
  );
  await waitFor(() => expect(state.settings.shortcuts.workbench_edit).toBe(""));
  fireEvent.click(screen.getByRole("button", { name: "Restore defaults" }));
  await waitFor(() =>
    expect(state.settings.shortcuts.workbench_edit).toBe("F2"),
  );
});

test("failed shortcut changes retain the draft and error while dispatch keeps the saved binding", async () => {
  const choose = vi.fn();
  function ActivePage() {
    useShortcutHandlers({ workbench_edit: { run: choose } });
    return null;
  }
  const { state } = setup(
    <>
      <ShortcutSettings />
      <ActivePage />
    </>,
  );
  const persist = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "settings.patch") throw Error("Shortcut conflict");
    return persist(method, params);
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Focus translation editor · Clear" }),
  );
  await screen.findByText("Error: Shortcut conflict");
  expect(
    screen.getByRole("textbox", { name: "Focus translation editor" }),
  ).toHaveProperty("value", "");
  expect(state.settings.shortcuts.workbench_edit).toBe("F2");
  fireEvent.keyDown(window, { key: "F2" });
  await waitFor(() => expect(choose).toHaveBeenCalledOnce());
  vi.mocked(call).mockImplementation(persist);
  fireEvent.click(
    screen.getByRole("button", {
      name: "Focus translation editor · Restore defaults",
    }),
  );
  await waitFor(() =>
    expect(screen.queryByText("Error: Shortcut conflict")).toBeNull(),
  );
  expect(
    screen.getByRole("textbox", { name: "Focus translation editor" }),
  ).toHaveProperty("value", "F2");
});

test("native registration failures appear beside their binding when settings opens and clear after recovery", async () => {
  const issue = { toggle_overlay: { binding: "Ctrl+Alt+T", kind: "conflict" } };
  vi.mocked(native.window).mockResolvedValue(issue as never);
  const onError = vi.fn();
  function Events() {
    useCoreEvents(() => {}, onError);
    return null;
  }
  setup(
    <>
      <Events />
      <ShortcutSettings />
    </>,
  );
  const input = screen.getByRole("textbox", {
    name: "Show/hide translation overlay",
  });
  const marker = await screen.findByRole("status");
  expect(marker.textContent).toContain("Conflict");
  expect(marker.parentElement?.querySelector(".shortcut-input input")).toBe(
    input,
  );
  expect(input.getAttribute("aria-invalid")).toBe("true");
  expect(screen.queryByText(/HotKey already registered/)).toBeNull();
  expect(native.window).toHaveBeenCalledWith("shortcut_status");
  const listener = vi.mocked(subscribe).mock.calls.at(-1)![0];
  act(() => listener("shortcut_status", {}));
  await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  expect(input.hasAttribute("aria-invalid")).toBe(false);
  expect(onError).not.toHaveBeenCalled();
});

test("duplicate draft bindings mark both rows and clearing one removes their conflict", async () => {
  vi.mocked(native.window).mockImplementation(async (action) => action === "shortcut_status" ? {} : null);
  setup(<ShortcutSettings />);
  const persist = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "settings.patch") throw Error("Duplicate shortcut");
    return persist(method, params);
  });
  const edit = screen.getByRole("textbox", {
    name: "Focus translation editor",
  });
  await act(async () => edit.focus());
  fireEvent.keyDown(edit, { key: "s", ctrlKey: true });
  await waitFor(() => expect(screen.getAllByRole("status")).toHaveLength(2));
  expect(edit).toHaveProperty("value", "Ctrl+S");
  const save = screen.getByRole("textbox", { name: "Save pending changes" });
  expect(save.getAttribute("aria-invalid")).toBe("true");
  expect(screen.queryByText("Error: Duplicate shortcut")).toBeNull();
  vi.mocked(call).mockImplementation(persist);
  fireEvent.click(
    screen.getByRole("button", { name: "Focus translation editor · Clear" }),
  );
  await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
});

test("conflict checks follow the shared catalog and ignore disabled or disjoint bindings", () => {
  const actions = [
    ...definitions,
    {
      id: "plugin:author.tools:save",
      group: "Tools",
      scope: "game",
      default: "Ctrl+S",
      allow_in_input: false,
      conflicts_with: ["toggle_overlay"],
    },
  ];
  expect(
    shortcutConflicts(actions, {
      application_save: "Ctrl+S",
      'plugin:author.tools:save': "Ctrl+S",
    }).application_save,
  ).toEqual([]);
  expect(
    shortcutConflicts(actions, { toggle_overlay: "F8", workbench_edit: "f8" })
      .toggle_overlay,
  ).toEqual(["workbench_edit"]);
  expect(
    shortcutConflicts(actions, { toggle_overlay: "", workbench_edit: "" })
      .toggle_overlay,
  ).toEqual([]);
});

test('game shortcuts reserve their keys with other game plugins and native registrations',()=>{
  const actions=shortcutDefinitions({shortcut_actions:definitions,runtime:{contributions:{shortcuts:[
    {id:'plugin:one:save',scope:'game'}, {id:'plugin:two:save',scope:'game'},
  ]}}} as unknown as InitialState);
  const conflicts=shortcutConflicts(actions,{'plugin:one:save':'F8','plugin:two:save':'F8',toggle_overlay:'F8'});
  expect(conflicts['plugin:one:save']).toEqual(['toggle_overlay','plugin:two:save']);
  expect(conflicts.toggle_overlay).toContain('plugin:one:save');
});

test("plugin shortcut groups and labels follow localized metadata without changing bindings", async () => {
  const shortcuts = [
    { id: "plugin:author.tools:move_speed", plugin_id: "author.tools", label: "Move speed", group: "Tools", command_id: "move_speed", default: "G" },
    { id: "plugin:author.other:inspect", plugin_id: "author.other", label: "Inspect", group: "Other tools", command_id: "inspect", default: "I" },
  ].map((row) => ({ ...row, generation: 1, scope: "game", allow_in_input: false, conflicts_with: [] }));
  const saved = { ...bindings, [shortcuts[0].id]: "Shift+G", [shortcuts[1].id]: "" };
  const plugins: Pick<Plugin, "id" | "name" | "ui">[] = [
    { id: "author.tools", name: "游戏工具", ui: { shortcuts: [{ id: "move_speed", name: "高速移动", command: "move_speed", keys: "G", scope: "game" }] } },
    { id: "author.other", name: "游戏工具", ui: {} },
  ];
  const { client } = setup(<ShortcutSettings />, "windows", {
    settings: { shortcuts: saved } as unknown as InitialState["settings"],
    runtime: { contributions: { shortcuts } } as unknown as InitialState["runtime"],
  }, plugins);
  await screen.findByRole("textbox", { name: "高速移动" });
  expect(screen.getAllByRole("heading", { name: "游戏工具", level: 2 })).toHaveLength(2);
  expect(screen.queryByText("author.tools")).toBeNull();
  expect(screen.getByRole("textbox", { name: "高速移动" })).toHaveProperty("value", "Shift+G");
  expect(screen.getByRole("textbox", { name: "Inspect" })).toHaveProperty("value", "");

  act(() => client.setQueryData(["plugins"], [
    { ...plugins[0], name: "Game tools", ui: { shortcuts: [{ ...plugins[0].ui.shortcuts![0], name: "Move speed" }] } },
    { ...plugins[1], name: "Other tools" },
  ]));
  await screen.findByRole("heading", { name: "Game tools", level: 2 });
  expect(screen.queryByRole("textbox", { name: "高速移动" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Move speed" })).toHaveProperty("value", "Shift+G");
  expect(screen.getByRole("textbox", { name: "Inspect" })).toHaveProperty("value", "");
  fireEvent.click(screen.getByRole("button", { name: "Move speed · Clear" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", {
    fields: { shortcuts: { ...saved, [shortcuts[0].id]: "" } },
  }));
});
