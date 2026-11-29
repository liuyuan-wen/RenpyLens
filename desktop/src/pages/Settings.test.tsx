// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { UiProvider } from "@renpylens/ui";
import Settings from "./Settings";
import { SettingsProvider } from "../state";
import { call } from "../api";
import { uiSettings } from "../features/registry";
import { pluginSettingsSections } from "../features/plugin-settings";
import messages from "../../../assets/locales/en_US.json";

vi.mock("../api", () => ({ call: vi.fn() }));

test("automatic name collection is enabled and can be switched off", async () => {
  const state = { runtime:{contributions:{actions:[],sections:[],settings:[],pages:[],shortcuts:[]},states:{names:'ready'},available:{'translation.names':{plugin_id:'names',generation:1}}}, messages, capabilities: { overlay: false }, translation_languages: ["English", "Chinese"],
    settings: { source_lang: "English", target_lang: "Chinese", auto_collect_names: true, prefetch_count: 10, shortcuts: {} } };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    return [] as never;
  });
  const pluginDescription = "Discover and classify names automatically.";
  const sections=pluginSettingsSections(state as never,[{id:'names',name:'Names',description:pluginDescription,enabled:true,compatible:true,settings:[],commands:[],ui:{}} as never]);
  const release=uiSettings.register('names',sections.get('names')!);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><UiProvider text={(key) => key}>
    <SettingsProvider><Settings page="translation" /></SettingsProvider>
  </UiProvider></QueryClientProvider>);
  const prefetch = await screen.findByRole("spinbutton", { name: "Prefetch lines" });
  expect(prefetch).toHaveProperty("value", "10");
  expect(prefetch.getAttribute("max")).toBe("20");
  expect(screen.getByText("Set to 0 to turn off story prefetch. The maximum is 20 lines.")).toBeTruthy();
  fireEvent.change(prefetch, { target: { value: "0" } });
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", { fields: { prefetch_count: 0 } }));
  fireEvent.click(screen.getByRole("tab", { name: "Names" }));
  const toggle = await screen.findByRole("switch", { name: "Collect proper names" });
  expect(screen.queryByText(pluginDescription)).toBeNull();
  expect(screen.getByText(messages["settings.auto_collect_names_tip"])).toBeTruthy();
  expect(toggle.getAttribute("aria-checked")).toBe("true");
  fireEvent.click(toggle);
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", { fields: { auto_collect_names: false } }));
  release();
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

test("game connection settings toggle individual adapter engines", async () => {
  const engines = [{id:"renpy", label:"Ren’Py", enabled:true}, {id:"rpgmaker", label:"RPG Maker", enabled:true}];
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return {
      messages, settings: { shortcuts: {} }, shortcut_actions: [], shortcut_defaults: {},
      capabilities: { platform: "windows" },
    } as never;
    if (method === "plugins.list")
      return [{id:"renpylens.engine_adapters", engines:structuredClone(engines)}] as never;
    if (method === "plugins.configure") {
      const { engine, engine_enabled } = (params as { values: { engine: string; engine_enabled: boolean } }).values;
      engines.find(row => row.id === engine)!.enabled = engine_enabled;
      return { values: {}, revision: 1 } as never;
    }
    throw Error(method);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><UiProvider><SettingsProvider>
    <Settings page="application" />
  </SettingsProvider></UiProvider></QueryClientProvider>);
  const tab = await screen.findByRole("tab", { name: messages["settings.game_connection"] });
  expect(screen.queryByRole("switch", { name: "Ren’Py" })).toBeNull();
  fireEvent.click(tab);
  fireEvent.click(await screen.findByRole("switch", { name: "Ren’Py" }));
  await waitFor(() => expect(screen.getByRole("switch", { name: "Ren’Py" }).getAttribute("aria-checked")).toBe("false"));
  expect(screen.getByRole("switch", { name: "RPG Maker" }).getAttribute("aria-checked")).toBe("true");
  client.clear();
});

test("application shortcuts opens directly and edits all OCR bindings", async () => {
  const ids = ["ocr_capture", "ocr_capture_current", "ocr_toggle_pause", "ocr_stop"];
  const overlayIds = ["toggle_overlay", "toggle_overlay_passthrough", "overlay_retranslate"];
  const bindings = {
    ...Object.fromEntries([...ids, ...overlayIds].map((id) => [id, ""])),
    ocr_capture: "Ctrl+/",
    toggle_overlay: "Ctrl+Q",
    show_main: "Ctrl+Alt+M",
  };
  const state = {
    messages,
    capabilities: { overlay: false, platform: "windows" },
    shortcut_actions: [
      ...overlayIds.map((id) => ({ id, group: "overlay" })),
      ...ids.map((id) => ({ id, group: "ocr" })),
      { id: "show_main", group: "application" },
    ].map((action) => ({ ...action, scope: "native", default: "", conflicts_with: [] })),
    shortcut_defaults: {},
    settings: { shortcuts: { ...bindings } },
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    return [] as never;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><UiProvider><SettingsProvider>
    <Settings page="application" tab="shortcuts" />
  </SettingsProvider></UiProvider></QueryClientProvider>);
  const shortcuts = await screen.findByRole("tab", { name: messages["settings.group.shortcuts"] });
  expect(shortcuts.getAttribute("aria-selected")).toBe("true");
  const ocrGroup = screen.getByRole("heading", { name: "OCR", level: 2 }).closest("section")!;
  const overlayGroup = screen.getByRole("heading", { name: messages["settings.shortcut_group.overlay"], level: 2 }).closest("section")!;
  for (const id of ids) {
    const label = messages[`settings.shortcut.${id}` as keyof typeof messages];
    expect(within(ocrGroup).getByRole("textbox", { name: label })).toBeTruthy();
    expect(within(overlayGroup).queryByRole("textbox", { name: label })).toBeNull();
  }
  expect(within(overlayGroup).getAllByRole("textbox")).toHaveLength(3);
  const applicationGroup = screen.getByRole("heading", { name: messages["settings.shortcut_group.application"], level: 2 }).closest("section")!;
  expect(within(applicationGroup).getByRole("textbox", { name: messages["settings.shortcut.show_main"] })).toHaveProperty("value", "Ctrl+Alt+M");
  expect(within(ocrGroup).getByRole("textbox", { name: messages["settings.shortcut.ocr_capture"] })).toHaveProperty("value", "Ctrl+/");
  fireEvent.click(screen.getByRole("button", {
    name: `${messages["settings.shortcut.ocr_capture"]} · ${messages["settings.shortcut_clear"]}`,
  }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", {
    fields: { shortcuts: { ...bindings, ocr_capture: "" } },
  }));
});

test("library has one online artwork switch and changes persist", async () => {
  const state = {
    shortcut_actions: [],
    shortcut_defaults: {},
    messages,
    capabilities: { overlay: false },
    settings: {
      ui_theme: "dark",
      ui_language: "auto",
      library_online_media: true,
      shortcuts: {},
    },
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    return [] as never;
  });
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <SettingsProvider>
        <Settings page="settings" />
      </SettingsProvider>
    </QueryClientProvider>,
  );
  const toggle = await screen.findByRole("switch", {
    name: "Automatically fetch online covers and gallery",
  });
  expect(toggle.getAttribute("aria-checked")).toBe("true");
  fireEvent.click(toggle);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("settings.patch", {
      fields: { library_online_media: false },
    }),
  );
});

test("bulk settings expose bounded concurrency and a single recovery switch", async () => {
  const state = {
    messages,
    capabilities: { overlay: false },
    translation_languages: ["English", "Chinese"],
    settings: {
      source_lang: "English",
      target_lang: "Chinese",
      keep_original_names: true,
      bulk_translate_concurrency: 2,
      bulk_translate_auto_recover: true,
      bulk_translate_batch_size: 10,
      bulk_translate_rpm: 60,
      shortcuts: {},
    },
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    return [] as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <UiProvider text={(key) => key}>
        <SettingsProvider>
          <Settings page="translation" />
        </SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  const concurrency = await screen.findByRole("spinbutton", {
    name: "Bulk concurrency",
  });
  expect(concurrency).toHaveProperty("value", "2");
  expect(concurrency.getAttribute("min")).toBe("1");
  expect(concurrency.getAttribute("max")).toBe("4");
  fireEvent.change(concurrency, { target: { value: "3" } });
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("settings.patch", {
      fields: { bulk_translate_concurrency: 3 },
    }),
  );
  const recover = screen.getByRole("switch", {
    name: "Retry failed texts after completion",
  });
  expect(recover.getAttribute("aria-checked")).toBe("true");
  fireEvent.click(recover);
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("settings.patch", {
      fields: { bulk_translate_auto_recover: false },
    }),
  );
  expect(
    screen.getByRole("spinbutton", { name: "Items per request" }),
  ).toHaveProperty("value", "10");
  expect(
    screen.getByRole("spinbutton", { name: "Request rate limit" }),
  ).toHaveProperty("value", "60");
});

test("overlay settings can be restored while the overlay is closed", async () => {
  const state = {
    messages,
    capabilities: { overlay: true },
    overlay_visible: false,
    translation_languages: ["English", "Chinese"],
    settings: { source_lang: "English", target_lang: "Chinese", shortcuts: {} },
  };
  vi.mocked(call).mockImplementation(async (method) => {
    if (method === "state.get") return state as never;
    return null as never;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <UiProvider text={(key) => key}>
        <SettingsProvider><Settings page="translation" /></SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  const restore = await screen.findByRole("button", { name: "Restore overlay settings" });
  fireEvent.click(restore);
  await waitFor(() => expect(call).toHaveBeenCalledWith("overlay.reset", { settings: true }));
  expect(screen.getByRole("button", { name: "Reset overlay position" })).toBeTruthy();
  expect(screen.getByRole("button", { name: /Show overlay/i })).toBeTruthy();
});

test("dialogue history exposes its range and can be disabled", async () => {
  const state = {
    messages,
    capabilities: { overlay: false },
    translation_languages: ["English", "Chinese"],
    settings: { source_lang: "English", target_lang: "Chinese", history_count: 8, shortcuts: {} },
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    return [] as never;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <UiProvider text={(key) => key}>
        <SettingsProvider><Settings page="translation" /></SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  const history = await screen.findByRole("spinbutton", { name: "History context lines" });
  expect(history).toHaveProperty("value", "8");
  expect(history.getAttribute("min")).toBe("0");
  expect(history.getAttribute("max")).toBe("50");
  const translations = screen.getByRole("switch", { name: "Include history translations" });
  expect(history.compareDocumentPosition(translations) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(translations.getAttribute("aria-checked")).toBe("false");
  fireEvent.change(history, { target: { value: "0" } });
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", { fields: { history_count: 0 } }));
  fireEvent.click(translations);
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", { fields: { provide_history_translations: true } }));
  await waitFor(() => expect(translations.getAttribute("aria-checked")).toBe("true"));
});
