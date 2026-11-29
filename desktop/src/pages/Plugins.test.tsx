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
import * as Tooltip from "@radix-ui/react-tooltip";
import { ServiceError } from "@renpylens/web-sdk";
import { call, native } from "../api";
import type { Plugin } from "../domain";
import { SettingsProvider } from "../state";
import { ModuleSaveContext, SaveRegistry } from "../features/saves";
import messages from "../../../assets/locales/zh_CN.json";
import Plugins from "./Plugins";


vi.mock("../api", () => ({
  call: vi.fn(),
  native: {
    chooseFile: vi.fn(),
    window: vi.fn(),
    open: vi.fn(),
    pluginWindow: vi.fn(),
  },
}));
beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  });
});
const clients: QueryClient[] = [];
afterEach(() => {
  cleanup();
  clients.splice(0).forEach((client) => client.clear());
  vi.resetAllMocks();
});
const tool = (fields: Partial<Plugin> = {}): Plugin => ({
  id: "test.tool",
  name: "我的工具",
  version: "1.0.0",
  enabled: false,
  builtin: false,
  restart_required: false,
  description: "处理游戏文本",
  usage: "在工作台使用此工具。",
  template: false,
  settings: [],
  values: {},
  commands: [],
  translators: [],
  ui: {},
  compatible: true,
  error: "",
  path: "C:/plugins/test.tool",
  ...fields,
});
function setup(initial = [tool()], states: Record<string, string> = {}, 
  feature_access: Record<string, {allowed:boolean;reason:string;required_tier:string}> = {}, folded = false) {
  localStorage.setItem("renpylens.plugin-groups.v1", JSON.stringify(folded ? [] : ["custom", "membership"]));
  const notify = vi.fn();
  let installed = initial;
  const state = { messages, locale: "zh_CN", settings: { plugins: {} } };
  const runtime = {
    contributions:{actions:[],sections:[],settings:[],pages:[],shortcuts:[]},
    states,
    errors: {},
    providers: {},
    bindings: {},
    pending: null,
    feature_access,
  };
  Object.assign(state,{runtime});
  vi.mocked(call).mockImplementation(async (method, supplied) => {
    const params = supplied as any;
    if (method === "state.get") return structuredClone(state) as never;
    if (method === "plugins.list") return structuredClone(installed) as never;
    if (method === "plugins.runtime") return structuredClone(runtime) as never;
    if (method === "plugins.configure") {
      installed = installed.map((item) =>
        item.id === params.plugin_id ? { ...item, ...params.values } : item,
      );
      const item = installed.find((row) => row.id === params.plugin_id)!;
      if (!item.restart_required)
        states[item.id] = item.enabled ? "ready" : "stopped";
      return { values: state.settings, revision: 1 } as never;
    }
    if (method === "plugins.uninstall") {
      installed = installed.filter((item) => item.id !== params.plugin_id);
      delete states[params.plugin_id];
      return structuredClone(installed) as never;
    }
    if (method === "plugins.stop_development") {
      installed = installed.filter((item) => item.id !== params.plugin_id);
      delete states[params.plugin_id];
      return { plugin_id: params.plugin_id, stopped: true } as never;
    }
    if (method === "settings.patch") return {values:state.settings,revision:1} as never;
    if (method === "plugins.reload") return structuredClone(installed) as never;
    if (method === "plugins.web_call") {
      const item = installed.find((row) => row.id === params.plugin_id)!;
      if (params.method === "context.get")
        return {
          plugin_id: item.id,
          locale: "zh_CN",
          theme: "light",
          scope: {},
        } as never;
      if (params.method === "settings.get")
        return { values: item.values, options: {} } as never;
      if (params.method === "settings.patch") {
        item.values = { ...item.values, ...params.params.fields };
        return { values: item.values, options: {} } as never;
      }
    }
    throw Error(method);
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  clients.push(client);
  const saves = new SaveRegistry();
  const register = (id: string, handler: (() => Promise<boolean>) | null) =>
    saves.register(id, handler);
  let onDrop: ((paths:string[]) => Promise<void>) | null = null;
  const registerDrop = (handler:typeof onDrop) => { onDrop = handler; };
  const page = () =>
    render(
      <QueryClientProvider client={client}>
        <Tooltip.Provider>
          <SettingsProvider>
            <ModuleSaveContext.Provider value={register}>
              <Plugins registerDrop={registerDrop} notify={notify} flushSaves={()=>saves.flush()} />
            </ModuleSaveContext.Provider>
          </SettingsProvider>
        </Tooltip.Provider>
      </QueryClientProvider>,
    );
  const view = page();
  return {
    notify,
    drop: (paths:string[]) => onDrop!(paths),
    view,
    page,
    saves,
    state,
    runtime,
    client,
    replace: (items: Plugin[]) => {
      installed = items;
    },
  };
}
const click = async (name: string | RegExp) => {
  const button = await screen.findByRole("button", { name });
  await waitFor(() => expect(button).toHaveProperty("disabled", false));
  fireEvent.click(button);
};

test.each([false, true])("membership shows a locked switch as off and restores saved enabled=%s when unlocked", async (enabled) => {
  const owner = "renpylens-story.prefetch";
  const app = setup([tool({id:owner, enabled, management_group:"membership"})], {[owner]: enabled ? "ready" : "stopped"},
    {[owner]:{allowed:false,reason:"MEMBERSHIP_REQUIRED",required_tier:"basic"}});
  const toggle = await screen.findByRole("switch", {name:`我的工具 · ${messages["plugins.enabled"]}`});
  expect(toggle).toHaveProperty("disabled", true);
  expect(toggle.getAttribute("aria-checked")).toBe("false");
  expect(screen.getByRole("button", { name: /^会员功能/ }).textContent).toContain("0/1 已启用");
  await click(/我的工具/);
  expect(await screen.findByText("需要标准版会员")).toBeTruthy();
  vi.mocked(native.open).mockResolvedValue(undefined);
  fireEvent.click(screen.getByRole("button", { name: "Patreon" }));
  expect(native.open).toHaveBeenCalledWith("https://www-map.h53633179.nyat.app:58385/member");
  fireEvent.click(screen.getByRole("button", { name: "爱发电" }));
  expect(native.open).toHaveBeenCalledWith("https://afdian.com/a/renpylens");
  fireEvent.click(toggle);
  expect(vi.mocked(call).mock.calls.some(([method])=>method==="plugins.configure")).toBe(false);
  await act(async () => {
    app.runtime.feature_access[owner] = {allowed:true,reason:"",required_tier:""};
    await app.client.invalidateQueries({queryKey:["application"]});
  });
  expect(toggle).toHaveProperty("disabled", false);
  expect(toggle.getAttribute("aria-checked")).toBe(String(enabled));
});

test("legacy Plus feature gates stay visible until the server grants access", async () => {
  const prefetch="renpylens-story.prefetch", embedded="renpylens-embedded.mode";
  const app=setup([tool({id:prefetch,management_group:"membership"}),tool({id:embedded,name:"内嵌翻译",management_group:"membership"})], {}, {
    [prefetch]:{allowed:true,reason:"",required_tier:""},
    [embedded]:{allowed:false,reason:"MEMBERSHIP_REQUIRED",required_tier:"plus"},
  });
  const basic=await screen.findByRole("switch",{name:`我的工具 · ${messages["plugins.enabled"]}`});
  const plus=screen.getByRole("switch",{name:`内嵌翻译 · ${messages["plugins.enabled"]}`});
  expect(basic).toHaveProperty("disabled",false);
  expect(plus).toHaveProperty("disabled",true);
  expect(await screen.findByText("需要升级版会员")).toBeTruthy();
  fireEvent.click(basic);
  await waitFor(()=>expect(call).toHaveBeenCalledWith("plugins.configure",{plugin_id:prefetch,values:{enabled:true}}));
  await act(async()=>{
    app.runtime.feature_access[embedded]={allowed:true,reason:"",required_tier:""};
    await app.client.invalidateQueries({queryKey:["application"]});
  });
  await waitFor(()=>expect(plus).toHaveProperty("disabled",false));
  fireEvent.click(plus);
  await waitFor(()=>expect(call).toHaveBeenCalledWith("plugins.configure",{plugin_id:embedded,values:{enabled:true}}));
});

test("official components remain searchable and technical details show their path", async () => {
  setup([
    tool(),
    tool({ id: "renpylens.settings", name: "设置服务", management_group: "system", builtin: true,
      enabled: true, source_kind: "official_source", disable_reason: "required" }),
    tool({ id: "renpylens-channel.builtin", name: "内置通道", management_group: "basic",
      builtin: true, enabled: true, source_kind: "official_binary", disable_reason: "required" }),
  ], {}, {}, true);
  const inventory = await screen.findByRole("tab", {name:messages["plugins.group.builtins"]});
  expect(inventory.getAttribute("aria-selected")).toBe("false");
  expect(screen.queryByText("设置服务")).toBeNull();
  await click(messages["plugins.documentation"]);
  await waitFor(() => expect(native.window).toHaveBeenCalledWith("open_plugin_documentation","zh_CN"));
  fireEvent.click(inventory);
  const search = await screen.findByRole("searchbox");
  expect(screen.queryByRole("button",{name:/自定义插件/})).toBeNull();
  fireEvent.change(search,{target:{value:"设置服务"}});
  await click(/设置服务/);
  fireEvent.click(await screen.findByText(messages["plugins.source_details"]));
  expect(await screen.findByText("C:/plugins/test.tool")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /使用本地修改版|切回官方版/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "编辑源码" })).toBeNull();
  fireEvent.change(search,{target:{value:""}});
  expect(screen.getByRole("button",{name:/设置服务/,expanded:true})).toBeTruthy();
  await click(/内置通道/);
  await screen.findByRole("button", { name: /^内置通道/, expanded: true });
  expect(screen.queryByText("官方二进制")).toBeNull();
  expect(screen.queryByText("在工作台使用此工具。")).toBeNull();
  expect(screen.queryByRole("button", { name: "编辑源码" })).toBeNull();
  expect(screen.queryByRole("switch")).toBeNull();
});

test("cover sources share one folded entry and keep their independent controls", async () => {
  setup([
    tool({ id: "renpylens.media.steam", name: "Steam 封面来源", management_group: "basic",
      builtin: true, enabled: true, source_kind: "official_source" }),
    tool({ id: "renpylens.media.vndb", name: "VNDB 封面来源", management_group: "basic",
      builtin: true, enabled: true, source_kind: "official_source" }),
  ]);
  const group = await screen.findByRole("button", { name: /^封面来源/ });
  expect(group.getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByRole("button", { name: "Steam 封面来源" })).toBeNull();
  fireEvent.click(group);
  fireEvent.click(screen.getByRole("switch", { name: /^Steam 封面来源/ }));
  await waitFor(() => expect(screen.getByRole("switch", { name: /^Steam 封面来源/ }).getAttribute("aria-checked")).toBe("false"));
  expect(screen.getByRole("switch", { name: /^VNDB 封面来源/ }).getAttribute("aria-checked")).toBe("true");
  await click("VNDB 封面来源");
  await click(messages["plugins.reload"]);
  await waitFor(() => expect(call).toHaveBeenCalledWith("plugins.reload", { plugin_id: "renpylens.media.vndb" }));
});

test("the log and about plugin lists its user pages without the developer showcase", async () => {
  setup([tool({
    name: "日志与关于页面",
    entry_pages: ["log", "about", "components"],
  })]);
  await click("日志与关于页面");
  const entries = (await screen.findByText(messages["plugins.entries"])).closest<HTMLElement>(".plugin-entries")!;
  expect(within(entries).getByText(messages["desktop.nav.log"])).toBeTruthy();
  expect(within(entries).getByText(messages["desktop.nav.about"])).toBeTruthy();
  expect(within(entries).queryByText(/components/i)).toBeNull();
});

test("external entries keep descriptions inside expanded rows and expose management buttons", async () => {
  setup([tool({ ui: {
    shortcuts: [{ id: "rollback", name: "对话回退", command: "rollback", keys: "Ctrl+Z" }],
  } })]);
  const item = await screen.findByRole("button", { name: /我的工具/ });
  const list = screen.getByLabelText(messages["plugins.installed_list"]);
  expect(within(list).queryByText("处理游戏文本")).toBeNull();
  await click(/我的工具/);
  expect(await within(list).findByText("处理游戏文本")).toBeTruthy();
  expect(within(list).queryByText("对话回退")).toBeNull();
  for (const key of ["plugins.reload", "plugins.open_folder", "plugins.uninstall"] as const)
    expect(within(list).getByRole("button", { name: messages[key] })).toBeTruthy();
  expect(item.textContent).not.toContain("v1.0.0");
  expect(item.textContent).not.toContain("test.tool");
  expect((await screen.findByText(/test.tool · v1.0.0/)).closest("details")?.open).toBe(
    false,
  );
  expect(
    screen.getByText("C:/plugins/test.tool").closest("details")?.open,
  ).toBe(false);
  fireEvent.click(screen.getByText(messages["plugins.source_details"]));
  expect(screen.queryByRole("button", { name: "编辑源码" })).toBeNull();
  expect(
    screen.queryByText(messages["desktop.plugin_no_description"]),
  ).toBeNull();
  const usage = screen.getByText("在工作台使用此工具。").closest("details");
  expect(usage?.open).toBe(false);
});

test("ZIP installation reports completion, and cancelling the picker reports nothing", async () => {
  const app = setup([]);
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "plugins.install") {
      app.replace([tool()]);
      return [tool()] as never;
    }
    return handler(method, params);
  });
  vi.mocked(native.chooseFile)
    .mockResolvedValueOnce(null)
    .mockResolvedValueOnce("C:/Downloads/tool.zip");
  await screen.findByText(messages["plugins.empty_title"]);
  await click(messages["plugins.install"]);
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: messages["plugins.install"] }),
    ).toHaveProperty("disabled", false),
  );
  expect(app.notify).not.toHaveBeenCalled();
  await click(messages["plugins.install"]);
  await waitFor(() =>
    expect(app.notify).toHaveBeenCalledWith(messages["plugins.installed"]),
  );
  await screen.findByRole("button", { name: /我的工具/ });
  expect(call).toHaveBeenCalledWith("plugins.install", {
    path: "C:/Downloads/tool.zip", replacement:{},
  });
});

test("enable, disable and reload use the selected external plugin", async () => {
  const { notify } = setup([
    tool(),
    tool({ id: "test.second", name: "另一个工具" }),
  ], {"test.tool":"ready"});
  const toggle = await screen.findByRole("switch", {
    name: `我的工具 · ${messages["plugins.enabled"]}`,
  });
  expect(toggle.closest(".plugin-categories")).toBeTruthy();
  expect(document.querySelector(".plugin-row-details [role='switch']")).toBeNull();
  fireEvent.click(toggle);
  await waitFor(() =>
    expect(notify).toHaveBeenCalledWith(messages["plugins.enabled_done"]),
  );
  expect(screen.queryByText(messages["plugins.enabled_done"])).toBeNull();
  await click(/我的工具/);
  await click(messages["plugins.reload"]);
  await waitFor(() =>
    expect(notify).toHaveBeenCalledWith(messages["plugins.reloaded"]),
  );
  expect(call).toHaveBeenCalledWith("plugins.reload", {
    plugin_id: "test.tool",
  });
  fireEvent.click(toggle);
  await waitFor(() =>
    expect(notify).toHaveBeenCalledWith(messages["plugins.disabled_done"]),
  );
  expect(screen.queryByText(messages["plugins.disabled_done"])).toBeNull();
  await screen.findByRole("button", { name: /我的工具/ });
  fireEvent.click(
    screen.getByRole("switch", {
      name: `另一个工具 · ${messages["plugins.enabled"]}`,
    }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("plugins.configure", {
      plugin_id: "test.second",
      values: { enabled: true },
    }),
  );
  expect(screen.getByRole("button", { name: /我的工具/, expanded: true })).toBeTruthy();
});

test("a confirmed toggle does not wait for a slow application or runtime refresh", async () => {
  const { notify } = setup([tool({enabled:true})], {"test.tool":"ready"});
  const toggle = await screen.findByRole("switch", {
    name: `我的工具 · ${messages["plugins.enabled"]}`,
  });
  const respond = vi.mocked(call).getMockImplementation()!;
  let finishRefresh!: () => void;
  const slowRefresh = new Promise<void>((resolve) => { finishRefresh = resolve; });
  vi.mocked(call).mockImplementation(async (...args) => {
    if (args[0] === "state.get" || args[0] === "plugins.runtime") await slowRefresh;
    return respond(...args);
  });
  try {
    fireEvent.click(toggle);
    await waitFor(() => {
      expect(toggle).toHaveProperty("disabled", false);
      expect(toggle.getAttribute("aria-checked")).toBe("false");
      expect(notify).toHaveBeenCalledWith(messages["plugins.disabled_done"]);
    });
    await screen.findByRole("button", {name:/我的工具/});
  } finally {
    finishRefresh();
  }
});

test("uninstall confirms local code deletion, supports cancellation and refreshes the list", async () => {
  const { notify } = setup();
  await click(/我的工具/);
  await click(messages["plugins.uninstall"]);
  let dialog = await screen.findByRole("dialog");
  expect(
    within(dialog).getByText(messages["plugins.uninstall_confirm"]),
  ).toBeTruthy();
  expect(
    vi
      .mocked(call)
      .mock.calls.some(([method]) => method === "plugins.uninstall"),
  ).toBe(false);
  fireEvent.click(
    within(dialog).getByRole("button", { name: messages["common.cancel"] }),
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await click(messages["plugins.uninstall"]);
  dialog = await screen.findByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: messages["plugins.uninstall"] }),
  );
  await waitFor(() =>
    expect(notify).toHaveBeenCalledWith(messages["plugins.uninstalled"]),
  );
  await screen.findByText(messages["plugins.empty_title"]);
  expect(call).toHaveBeenCalledWith("plugins.uninstall", {
    plugin_id: "test.tool",
  });
});

test("uninstall errors stay in the dialog and preserve the installed entry", async () => {
  setup();
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "plugins.uninstall")
      throw new ServiceError({
        code: "PLUGIN_IN_USE",
        message: "test.consumer depends on test.tool",
      });
    return handler(method, params);
  });
  await click(/我的工具/);
  await click(messages["plugins.uninstall"]);
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: messages["plugins.uninstall"] }),
  );
  await within(dialog).findByText(messages["plugins.in_use"]);
  expect(
    within(dialog)
      .getByText(/test.consumer depends/)
      .closest("details")?.open,
  ).toBe(false);
});

test("pending foundational changes explain restart and do not attempt hot reload", async () => {
  setup([tool({ enabled: true, restart_required: true, restart_pending:true })]);
  await click(/重启后生效/);
  await screen.findByText(messages["plugins.restart"]);
  expect(screen.queryByRole("button",{name:messages["plugins.reload"]})).toBeNull();
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "plugins.reload"),
  ).toBe(false);
});

test("cleanup failures keep a visible restart instruction and collapse the raw error", async () => {
  const app = setup([tool({ enabled: true })], { "test.tool": "ready" });
  const handler = vi.mocked(call).getMockImplementation()!;
  const detail = "release failed. Restart before retrying.";
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "plugins.reload") {
      app.replace([
        tool({ enabled: true, restart_required: true, cleanup_required: true, error: detail }),
      ]);
      throw new ServiceError({
        code: "PLUGIN_CLEANUP",
        message: detail,
        details: { restart_required: true },
      });
    }
    return handler(method, params);
  });
  await click(/我的工具/);
  await click(messages["plugins.reload"]);
  await waitFor(() =>
    expect(
      screen.getAllByText(messages["plugins.cleanup_restart"]).length,
    ).toBeGreaterThan(0),
  );
  screen
    .getAllByText(detail)
    .forEach((element) => expect(element.closest("details")?.open).toBe(false));
  app.view.unmount();
  app.page();
  await click(/我的工具/);
  await screen.findByText(messages["plugins.cleanup_restart"]);
  screen
    .getAllByText(detail)
    .forEach((element) => expect(element.closest("details")?.open).toBe(false));
});

test("expanding and collapsing another plugin keeps the first form open and saves its drafts", async () => {
  const configured = tool({
    enabled: true,
    settings: [
      { id: "token", label: "访问密钥", type: "password", default: "" },
    ],
    values: { token: "" },
  });
  const app = setup([
    configured,
    tool({ id: "test.second", name: "另一个工具", settings: [] }),
  ], {"test.tool":"ready"});
  await click(/我的工具/);
  const input = await screen.findByLabelText("访问密钥", { exact: true });
  fireEvent.change(input, {
    target: { value: "draft-before-switch" },
  });
  fireEvent.click(screen.getByRole("button", { name: /另一个工具/ }));
  await screen.findByRole("button", { name: /另一个工具/, expanded: true });
  expect(screen.getByRole("button", { name: /我的工具/, expanded: true })).toBeTruthy();
  expect(screen.getByLabelText("访问密钥", { exact: true })).toBe(input);
  expect(
    vi
      .mocked(call)
      .mock.calls.some(
        ([method, params]: any) =>
          method === "plugins.web_call" &&
          params.method === "settings.patch" &&
          params.params.fields.token === "draft-before-switch",
      ),
  ).toBe(true);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "另一个工具" } });
  expect(screen.queryByRole("button", { name: /我的工具/ })).toBeNull();
  expect(input.isConnected).toBe(true);
  fireEvent.change(search, { target: { value: "" } });
  expect(screen.getByLabelText("访问密钥", { exact: true })).toBe(input);
  await click(/另一个工具/);
  await screen.findByRole("button", { name: /另一个工具/, expanded: false });
  expect(input).toHaveProperty("value", "draft-before-switch");
  expect(screen.getByRole("button", { name: /我的工具/, expanded: true })).toBeTruthy();
  fireEvent.change(input, { target: { value: "draft-before-reload" } });
  await click(messages["plugins.reload"]);
  await waitFor(() =>
    expect(app.notify).toHaveBeenCalledWith(messages["plugins.reloaded"]),
  );
  const requests = vi.mocked(call).mock.calls;
  const saved = requests.findIndex(
    ([method, params]: any) =>
      method === "plugins.web_call" &&
      params.method === "settings.patch" &&
      params.params.fields.token === "draft-before-reload",
  );
  const reloaded = requests.findIndex(
    ([method]) => method === "plugins.reload",
  );
  expect(saved).toBeGreaterThan(-1);
  expect(saved).toBeLessThan(reloaded);
  await act(async () => {
    expect(await app.saves.flush()).toBe(true);
  });
});

test("a failed settings save blocks switching, reloading and uninstalling until retry", async () => {
  const app = setup([
    tool({
      enabled: true,
      settings: [
        { id: "token", label: "访问密钥", type: "password", default: "" },
      ],
      values: { token: "" },
    }),
    tool({ id: "test.second", name: "另一个工具" }),
  ], {"test.tool":"ready"});
  const handler = vi.mocked(call).getMockImplementation()!;
  let fail = true;
  vi.mocked(call).mockImplementation(async (method, params: any) => {
    if (
      method === "plugins.web_call" &&
      params.method === "settings.patch" &&
      fail
    )
      throw Error("save failed");
    return handler(method, params);
  });
  await click(/我的工具/);
  const input = await screen.findByLabelText("访问密钥", { exact: true });
  fireEvent.change(input, { target: { value: "keep draft" } });
  await click(messages["plugins.reload"]);
  await screen.findAllByText(/save failed/);
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "plugins.reload"),
  ).toBe(false);
  await click(messages["plugins.uninstall"]);
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /另一个工具/ }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: /另一个工具/ })).toHaveProperty(
      "disabled",
      false,
    ),
  );
  expect(screen.getByRole("button", { name: /我的工具/, expanded: true })).toBeTruthy();
  expect(input).toHaveProperty("value", "keep draft");
  fail = false;
  await click(messages["plugins.reload"]);
  await waitFor(() =>
    expect(app.notify).toHaveBeenCalledWith(messages["plugins.reloaded"]),
  );
  await act(async () => {
    expect(await app.saves.flush()).toBe(true);
  });
});

test("a development mount stops through its own operation after saving drafts", async () => {
  setup(
    [
      tool({
        development: true,
        enabled: true,
        settings: [
          { id: "token", label: "访问密钥", type: "password", default: "" },
        ],
        values: { token: "" },
      }),
    ],
    { "test.tool": "ready" },
  );
  await click(/我的工具/);
  fireEvent.change(await screen.findByLabelText("访问密钥", { exact: true }), {
    target: { value: "development draft" },
  });
  expect(screen.queryByRole("switch")).toBeNull();
  expect(
    screen.queryByRole("button", { name: messages["plugins.uninstall"] }),
  ).toBeNull();
  await click(messages["plugins.stop_development"]);
  await screen.findByText(messages["plugins.empty_title"]);
  const requests = vi.mocked(call).mock.calls;
  const saved = requests.findIndex(
    ([method, params]: any) =>
      method === "plugins.web_call" &&
      params.method === "settings.patch" &&
      params.params.fields.token === "development draft",
  );
  const stopped = requests.findIndex(
    ([method]) => method === "plugins.stop_development",
  );
  expect(saved).toBeGreaterThan(-1);
  expect(saved).toBeLessThan(stopped);
});

test("replacement requires confirmation of the installed and incoming versions", async () => {
  const { notify, drop } = setup();
  const original = vi.mocked(call).getMockImplementation()!;
  const versions = {id:"test.tool", installed:"1.0.0", incoming:"2.0.0"};
  vi.mocked(native.chooseFile).mockResolvedValue("C:/Downloads/tool.zip");
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method !== "plugins.install") return original(method,params);
    if (!(params as {replacement?:{id?:string}}).replacement?.id)
      throw new ServiceError({code:"PLUGIN_REPLACE_CONFIRM",message:"Confirm",details:{name:"我的工具",...versions}});
    return [tool({version:"2.0.0"})] as never;
  });
  await screen.findByRole("searchbox");
  await act(async () => { await drop(["C:/Downloads/tool.zip"]); });
  let dialog = await screen.findByRole("dialog");
  expect(dialog.textContent).toContain("1.0.0 → 待安装版本 2.0.0");
  fireEvent.click(within(dialog).getByRole("button",{name:messages["common.cancel"]}));
  expect(notify).not.toHaveBeenCalled();
  await click(messages["plugins.install"]);
  dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button",{name:messages["plugins.replace_files"]}));
  await waitFor(() => expect(notify).toHaveBeenCalledWith(messages["plugins.installed"]));
  expect(call).toHaveBeenCalledWith("plugins.install",{path:"C:/Downloads/tool.zip", replacement:versions});
});

test("filtering finds disabled plugins in folded groups and still lets the player fold results", async () => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  setup([tool({id:"test.storage",name:"存储",management_group:"system",enabled:true}),tool({name:"工具",management_group:"game_tools"})], {}, {}, true);
  const filter = await screen.findByRole("combobox",{name:messages["library.filter"]});
  fireEvent.keyDown(filter,{key:"ArrowDown"});
  fireEvent.click(await screen.findByRole("option",{name:messages["plugins.status_disabled"]}));
  expect(screen.queryByRole("button",{name:/存储/})).toBeNull();
  expect(await screen.findByRole("switch",{name:/工具 · 启用插件/})).toBeTruthy();
  await click(/^游戏工具/);
  expect(screen.queryByRole("switch",{name:/工具 · 启用插件/})).toBeNull();
});

test("searching by group keeps local game guides separate from the bundled tools", async () => {
  setup([
    tool({id:"renpylens-tools.renpy",name:"Ren’Py 工具",category:"tools",management_group:"game_tools"}),
    tool({id:"local.guide",name:"游戏攻略",category:"tools",management_group:"custom"}),
  ], {}, {}, true);
  const search = await screen.findByRole("searchbox");
  fireEvent.change(search,{target:{value:"自定义插件"}});
  expect(await screen.findByRole("button",{name:/^游戏攻略/})).toBeTruthy();
  expect(screen.queryByRole("button",{name:/Ren’Py/})).toBeNull();
  fireEvent.change(search,{target:{value:"游戏工具"}});
  expect(await screen.findByRole("button",{name:/^Ren’Py 工具/})).toBeTruthy();
  expect(screen.queryByRole("button",{name:/^游戏攻略/})).toBeNull();
});
