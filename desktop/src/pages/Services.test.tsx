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
import * as Tooltip from "@radix-ui/react-tooltip";
import Services from "./Services";
import { call, native } from "../api";
import { SettingsProvider } from "../state";
import messages from "../../../assets/locales/zh_CN.json";
import english from "../../../assets/locales/en_US.json";
import type { BuiltinKeyInfo } from "../../../packages/protocol";
import { normalizeProviderModel, selectedProviderModel } from "../providers";

vi.mock("../api", () => ({ call: vi.fn(), native: { open: vi.fn() } }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

function setup(expiry: string | null = null, apiKey = "saved-key") {
  const metadata: BuiltinKeyInfo = { plan: apiKey ? "basic" : "free", tier_name: apiKey ? "Basic" : "Free",
    state: expiry && Date.parse(expiry) < Date.now() ? "expired" : apiKey ? "active" : "unissued",
    expires_at: expiry, is_hwid_key: !apiKey, using_free: Boolean(expiry && Date.parse(expiry) < Date.now()) };
  const state = {
    messages,
    runtime: {contributions:{actions:[],sections:[],settings:[],pages:[],shortcuts:[]},states:{channel:'ready'},available:{'builtin.channel':{plugin_id:'channel',generation:1}}},
    providers: [
      {
        id: "builtin",
        name: "内置通道",
        protocol: "builtin",
        url: "https://catalog.test/v1",
        api_key: "saved-key",
        model: "model-a",
        recommended_models: ["model-a"],
      },
    ],
    settings: {
      builtin_url: "https://catalog.test/v1",
      builtin_api_key: apiKey,
      builtin_api_expiry: expiry,
      builtin_key_info: metadata as Partial<BuiltinKeyInfo>,
      builtin_free_api_key: "hidden-free-key",
      builtin_plus_trial_info: {} as Partial<BuiltinKeyInfo>,
      builtin_model: "model-a",
      builtin_nodes: [{ name: "测试节点", url: "https://catalog.test/v1" }],
      provider_models: { builtin: ["model-a"] },
    },
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return { ...state } as never;
    if (method === "settings.patch") {
      const fields = (params as { fields: Record<string, unknown> }).fields;
      state.settings = {
        ...state.settings,
        ...("builtin_api_key" in fields && fields.builtin_api_key !== state.settings.builtin_api_key
          ? { builtin_api_expiry: "", builtin_key_info: {} } : {}),
        ...fields,
      };
      return { values: state.settings } as never;
    }
    if (method === "translation.key_info") {
      const info = state.settings.builtin_key_info.state ? state.settings.builtin_key_info : metadata;
      state.settings.builtin_key_info = info;
      return info as never;
    }
    return [] as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <SettingsProvider>
        <Tooltip.Provider>
          <Services navigate={vi.fn()} />
        </Tooltip.Provider>
      </SettingsProvider>
    </QueryClientProvider>,
  );
  return { client, state };
}

test("subscription tier and permanent status follow the interface language", async () => {
  const { client, state } = setup();
  await screen.findByText("标准版 · 无到期时间");
  expect(screen.getByRole("button", { name: "刷新 Key 信息" })).toBeTruthy();
  expect(screen.getByLabelText("API Key")).toHaveProperty("value", "saved-key");
  act(() => client.setQueryData(["application"], { ...state, messages: english }));
  await screen.findByText("Standard · No expiration");
  expect(screen.getByRole("button", { name: "AFDIAN" })).toBeTruthy();
  expect(screen.queryByText("爱发电 / AFDIAN")).toBeNull();
  expect(screen.queryByText("__NO_EXPIRY__")).toBeNull();
});

test("built-in node labels follow the interface language while custom names remain intact", async () => {
  const { client, state } = setup();
  await screen.findByText("测试节点");
  const nodes = [
    { name: "中国大陆节点", url: "https://china.test/v1" },
    { name: "全球节点", url: "https://global.test/v1" },
    { name: "我的节点", url: "https://custom.test/v1" },
  ];
  for (const [index, label] of [[0, "China mainland node"], [1, "Global node"], [2, "我的节点"]] as const) {
    act(() => client.setQueryData(["application"], {
      ...state, messages: english,
      settings: { ...state.settings, builtin_nodes: nodes, builtin_url: nodes[index].url },
    }));
    await screen.findByText(label);
  }
});

test("empty subscription input shows Free and refresh never requests or exposes a free key", async () => {
  setup(null, "");
  await screen.findByText("免费版");
  const input = screen.getByLabelText("API Key");
  expect(input).toHaveProperty("value", "");
  expect(input.getAttribute("placeholder")).toBe("留空使用免费版");
  expect(screen.queryByRole("button", { name: /获取试用|获取免费/ })).toBeNull();
  expect(screen.queryByDisplayValue("hidden-free-key")).toBeNull();
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "translation.key_info")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "刷新 Key 信息" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("translation.key_info"));
  await screen.findByText("免费版");
  expect(input).toHaveProperty("value", "");
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "translation.trial")).toBe(false);
});

test("key refresh shows progress and prevents duplicate requests", async () => {
  setup();
  const handler = vi.mocked(call).getMockImplementation()!;
  let finish!: () => void;
  vi.mocked(call).mockImplementation((method, params) => method === "translation.key_info"
    ? new Promise((resolve) => { finish = () => resolve({} as never); }) : handler(method, params));
  const refresh = await screen.findByRole("button", { name: "刷新 Key 信息" });
  fireEvent.click(refresh);
  await screen.findByText("刷新中...");
  expect(refresh).toHaveProperty("disabled", true);
  fireEvent.click(refresh);
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "translation.key_info")).toHaveLength(1);
  await act(async () => finish());
  await screen.findByText("标准版 · 无到期时间");
  expect(refresh).toHaveProperty("disabled", false);
});

test("expired keys retain one subscription entry and editing clears old details", async () => {
  setup("2020-01-01T12:30:00Z");
  vi.mocked(native.open).mockResolvedValue(undefined);
  const expired = await screen.findByText("到期，正在使用免费版");
  expect(expired.getAttribute("data-state")).toBe("error");
  expect(screen.queryByRole("button", { name: "购买 / 7 天试用" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Patreon" }));
  await waitFor(() => expect(native.open).toHaveBeenCalledWith("https://www-map.h53633179.nyat.app:58385/member"));
  fireEvent.click(screen.getByRole("button", { name: "爱发电" }));
  await waitFor(() => expect(native.open).toHaveBeenCalledWith("https://afdian.com/a/renpylens"));
  fireEvent.change(screen.getByLabelText("API Key"), { target: { value: "member-key" } });
  expect(screen.queryByText("到期，正在使用免费版")).toBeNull();
  expect(screen.queryByText(/标准版/)).toBeNull();
});

test("server renewal replaces cached expiry before labelling membership expired", async () => {
  const { state } = setup("2020-01-01T00:00:00Z");
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) => {
    if (method === "translation.key_info") {
      state.settings.builtin_key_info = { ...state.settings.builtin_key_info, state: "active",
        expires_at: "2099-01-01T00:00:00Z", using_free: false };
      return Promise.resolve(state.settings.builtin_key_info as never);
    }
    return handler(method, params);
  });
  await screen.findByText(/标准版 · .*2099/);
  expect(screen.queryByText("到期，正在使用免费版")).toBeNull();
});

test.each(["success", "unavailable", "failed"] as const)("Plus trial %s gives inline feedback and refreshes exactly once", async (status) => {
  setup(null, "");
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) => {
    if (method === "translation.plus_trial") return Promise.resolve({ status } as never);
    if (method === "translation.key_info" && status === "success") return Promise.resolve({
      plan: "plus", tier_name: "Plus", state: "active", expires_at: "2099-01-01T00:00:00Z",
      is_hwid_key: false, is_plus_trial: true, using_free: false,
    } as never);
    return handler(method, params);
  });
  const button = await screen.findByRole("button", { name: "试用 Plus" });
  expect(button.compareDocumentPosition(screen.getByRole("button", { name: "Patreon" })) &
    Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  fireEvent.click(button);
  const label = {success: "试用领取成功", unavailable: "试用暂未开放", failed: "试用领取失败"}[status];
  const notice = await screen.findByText(label);
  await waitFor(() => expect(button).toHaveProperty("disabled", false));
  expect(notice.closest(".field-label")?.nextElementSibling).toBe(button.closest(".field-control"));
  expect(button.nextElementSibling).toBe(screen.getByRole("button", { name: "Patreon" }));
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "translation.key_info")).toHaveLength(1);
  if (status === "success") await screen.findByText(/试用 Plus · .*2099/);
});

test("expired Plus trial reports the Free fallback with an empty subscription field", async () => {
  const { client, state } = setup(null, "");
  const expired: BuiltinKeyInfo = {plan: "plus", tier_name: "Plus", state: "expired",
    expires_at: "2020-01-01T00:00:00Z", is_hwid_key: false, is_plus_trial: true, using_free: true};
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "translation.key_info" ? Promise.resolve(expired as never) : handler(method, params));
  state.settings.builtin_plus_trial_info = expired;
  act(() => client.setQueryData(["application"], { ...state }));
  const label = await screen.findByText("到期，正在使用免费版");
  expect(label.getAttribute("data-state")).toBe("error");
  expect(screen.getByLabelText("API Key")).toHaveProperty("value", "");
});

test("confirmed legacy free keys disappear from the input after the read-only lookup", async () => {
  const { client, state } = setup(null, "legacy-free");
  state.settings.builtin_key_info = {};
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) => {
    if (method === "translation.key_info") {
      state.settings.builtin_api_key = "";
      state.settings.builtin_key_info = { plan: "free", tier_name: "Free", state: "active", expires_at: null, is_hwid_key: true };
      return Promise.resolve(state.settings.builtin_key_info as never);
    }
    return handler(method, params);
  });
  act(() => client.setQueryData(["application"], { ...state }));
  await screen.findByText("免费版");
  expect(screen.getByLabelText("API Key")).toHaveProperty("value", "");
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "translation.trial")).toBe(false);
});

test.each(["invalid", "blocked"] as const)("%s subscription keys show their state without switching to free", async (stateName) => {
  const { client, state } = setup();
  state.settings.builtin_key_info = { ...state.settings.builtin_key_info, state: stateName };
  act(() => client.setQueryData(["application"], { ...state }));
  await screen.findByText(stateName === "invalid" ? "API Key 无效" : "API Key 已停用");
  expect(screen.getByLabelText("API Key")).toHaveProperty("value", "saved-key");
  expect(screen.queryByText("免费版")).toBeNull();
  fireEvent.change(screen.getByLabelText("API Key"), { target: { value: "" } });
  await screen.findByText("免费版");
});

test("refresh failures stay beside the button and can be retried", async () => {
  setup(null, "");
  const handler = vi.mocked(call).getMockImplementation()!;
  let attempts = 0;
  vi.mocked(call).mockImplementation((method, params) => method === "translation.key_info" && ++attempts === 1
    ? Promise.reject(new Error("服务暂时不可用")) : handler(method, params));
  const button = await screen.findByRole("button", { name: "刷新 Key 信息" });
  fireEvent.click(button);
  const failure = await screen.findByText("刷新失败");
  expect(failure.previousElementSibling).toBe(button);
  expect(failure.getAttribute("title")).toContain("服务暂时不可用");
  expect(button).toHaveProperty("disabled", false);
  fireEvent.click(button);
  await screen.findByText("免费版");
  expect(screen.queryByText("刷新失败")).toBeNull();
});

test("model testing flushes pending key edits and a failed save prevents the request", async () => {
  const { state } = setup();
  const handler = vi.mocked(call).getMockImplementation()!;
  let failSave = true;
  vi.mocked(call).mockImplementation((method, params) => {
    if (method === "settings.patch" && failSave)
      return Promise.reject(new Error("保存失败"));
    if (method === "translation.test") {
      expect(state.settings.builtin_api_key).toBe("edited-key");
      return Promise.resolve({ milliseconds: 20 } as never);
    }
    return handler(method, params);
  });
  const button = await screen.findByRole("button", { name: "测试模型连接" });
  fireEvent.change(screen.getByLabelText("API Key"), {
    target: { value: "edited-key" },
  });
  fireEvent.click(button);
  await waitFor(() => expect(button).toHaveProperty("disabled", false));
  expect(screen.getByRole("status").textContent).toContain("保存失败");
  expect(
    vi
      .mocked(call)
      .mock.calls.some(([method]) => method === "translation.test"),
  ).toBe(false);
  failSave = false;
  fireEvent.click(button);
  await screen.findByText("连接成功 · 20 ms");
  expect(call).toHaveBeenCalledWith("translation.test", {
    provider_id: "builtin",
  });
});

test("built-in model aliases collapse fetched and saved choices without affecting other services", async () => {
  const { client, state } = setup();
  await screen.findByRole("button", { name: "模型" });
  act(() => client.setQueryData(["application"], { ...state, settings: {
    ...state.settings,
    builtin_model: "Qwen3-8B-FP8",
    provider_models: { builtin: ["模型1", "Qwen3-8B-FP8"] },
    custom_select_options: { "models:builtin": ["Qwen3-8B-FP8"] },
  } }));
  await waitFor(() => expect(screen.getByRole("button", { name: "模型" }).textContent).toContain(messages["engine.model1"]));
  fireEvent.keyDown(screen.getByRole("button", { name: "模型" }), { key: "ArrowDown" });
  await screen.findByRole("menuitemradio", { name: messages["engine.model1"] });
  expect(screen.queryByText("Qwen3-8B-FP8")).toBeNull();
  expect(screen.getAllByRole("menuitemradio")).toHaveLength(1);
  expect(normalizeProviderModel("openai", "Qwen3-8B-FP8")).toBe("Qwen3-8B-FP8");
  expect(selectedProviderModel({ ...state.providers[0], model: "Qwen3-8B-FP8" }, undefined)).toBe("模型1");
});

test.each([{ models: ["模型1"] }, { models: ["模型1", "模型2"] },
  { models: ["模型1", "Qwen3-8B-FP8"], expected: ["模型1"] }])(
  "the built-in catalog fallback reports the returned model count ($models)",
  async ({ models, expected = models }) => {
    const { state } = setup();
    const handler = vi.mocked(call).getMockImplementation()!;
    vi.mocked(call).mockImplementation((method, params) =>
      method === "translation.models"
        ? Promise.resolve(models as never)
        : handler(method, params),
    );
    fireEvent.click(await screen.findByRole("button", { name: "获取" }));
    await screen.findByText(`获取到 ${expected.length} 个模型`);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(state.settings.provider_models.builtin).toEqual(expected);
    expect(state.settings.builtin_model).toBe("model-a");
  },
);

test("failed catalog requests show a readable error and retain existing model options", async () => {
  const { state } = setup();
  const handler = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "translation.models"
      ? Promise.reject(new Error(messages["desktop.models_timeout"]))
      : handler(method, params),
  );
  fireEvent.click(await screen.findByRole("button", { name: "获取" }));
  const error = await screen.findByRole("alert");
  expect(error.textContent).toBe(messages["desktop.models_timeout"]);
  expect(state.settings.builtin_model).toBe("model-a");
  expect(state.settings.provider_models.builtin).toEqual(["model-a"]);
  expect(screen.getByRole("button", { name: "模型" }).textContent).toContain(
    "model-a",
  );
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "settings.patch"),
  ).toBe(false);
});

test("visible service choices update without flashing into a disabled state", async () => {
  setup();
  const filter = await screen.findByRole("button", { name: "显示服务" });
  const handler = vi.mocked(call).getMockImplementation()!;
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (
      method === "settings.patch" &&
      "hidden_translation_services" in
        (params as { fields: Record<string, unknown> }).fields
    )
      await pending;
    return handler(method, params);
  });

  fireEvent.pointerDown(filter, { button: 0, ctrlKey: false });
  const item = await screen.findByRole("menuitemcheckbox", {
    name: "内置通道",
  });
  fireEvent.click(item);

  await waitFor(() =>
    expect(
      screen
        .getByRole("menuitemcheckbox", { name: "内置通道" })
        .getAttribute("aria-checked"),
    ).toBe("false"),
  );
  expect(filter).toHaveProperty("disabled", false);
  expect(
    screen
      .getByRole("menuitemcheckbox", { name: "内置通道" })
      .hasAttribute("data-disabled"),
  ).toBe(false);
  fireEvent.click(screen.getByRole("menuitemcheckbox", { name: "内置通道" }));
  await waitFor(() =>
    expect(
      screen
        .getByRole("menuitemcheckbox", { name: "内置通道" })
        .getAttribute("aria-checked"),
    ).toBe("true"),
  );

  release();
  await waitFor(() => {
    const writes = vi
      .mocked(call)
      .mock.calls.filter(([method]) => method === "settings.patch");
    expect(writes.map(([, params]) => params)).toEqual([
      { fields: { hidden_translation_services: ["builtin"] } },
      { fields: { hidden_translation_services: [] } },
    ]);
  });
});
