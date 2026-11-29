// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  cleanup,
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { UiProvider } from "@renpylens/ui";
import OcrSettingsSection from "./ocr";
import type { ModuleServices } from "./index";
import { SettingsProvider } from "../state";
import { call } from "../api";
import messages from "../../../assets/locales/en_US.json";

vi.mock("../api", () => ({ call: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function setup(provider = "openai", active = false, services?: ModuleServices) {
  const config = {
    provider,
    timeout_seconds: 0,
    recognition: {
      direction: "auto",
      merge_lines: true,
      merge_distance: 0.65,
      confidence: 0.5,
      box_threshold: 0.5,
      unclip_ratio: 1.6,
    },
    image: {
      scale: 1,
      rotation: 0,
      grayscale: false,
      contrast: 1,
      denoise: false,
      invert: false,
      binary: "none",
      threshold: 128,
    },
    text: { rules: [], ignore: [], min_length: 1 },
    automation: {
      mode: "change",
      poll_ms: 200,
      stable_ms: 300,
      stable_tolerance: 0,
      duplicate_tolerance: 0,
      text_similarity: 100,
    },
    style: {
      inherit: true,
      font_family: "",
      recent_fonts: [],
      color: "#ffffff",
      background: "#202020",
      opacity: 0.9,
      window_opacity: 1,
      alignment: "top_left",
      auto_fit: true,
      min_size: 10,
      max_size: 0,
      show_source: false,
    },
    display: "position",
    interval_ms: 1000,
    openai: {
      url: "http://localhost:8080/v1",
      api_key: "saved-key",
      model: "vision",
      instructions: "",
      max_tokens: 4096,
    },
    baidu: { api_key: "", secret_key: "" },
    tencent: { secret_id: "", secret_key: "", region: "ap-guangzhou" },
  };
  const state = {
    messages,
    settings: { ocr: config, shortcuts: {} },
    capabilities: { platform: "windows" },
    shortcut_actions: [],
    shortcut_defaults: {},
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") {
      Object.assign(state.settings, (params as { fields: object }).fields);
      return { values: { ...state.settings } } as never;
    }
    if (method.startsWith("ocr.preview."))
      return {
        id: "test",
        image_revision: 0,
        busy: false,
        stage: "idle",
        error: "",
        original: "",
        processed: "",
        width: 0,
        height: 0,
        raw: [],
        blocks: [],
        elapsed_ms: 0,
        image_difference: null,
        text_similarity: null,
      } as never;
    if (method === "ocr.result")
      return {
        session_id: "session",
        revision: 1,
        blocks: [],
        image: "",
        width: 0,
        height: 0,
      } as never;
    return {
      active,
      session_id: "session",
      automatic: true,
      paused: false,
      stage: "ready",
      result_revision: 1,
      actions: active
        ? ["stop", "pause", "capture_current", "refresh", "reselect", "adjust_region"]
        : [],
      models: { running: false, det_ready: false, rec_ready: false, error: "" },
    } as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const mount = () =>
    render(
      <QueryClientProvider client={client}>
        <UiProvider>
          <SettingsProvider>
            <OcrSettingsSection services={services} />
          </SettingsProvider>
        </UiProvider>
      </QueryClientProvider>,
    );
  const view = mount();
  return { ...state, client, mount, unmount: view.unmount };
}

test("shortcut settings jump directly to the application shortcuts tab", async () => {
  const navigate = vi.fn(async () => {});
  setup("local", false, { navigate } as unknown as ModuleServices);
  fireEvent.click(
    await screen.findByRole("button", { name: "Shortcut settings" }),
  );
  expect(navigate).toHaveBeenCalledWith("application", { tab: "shortcuts" });
  expect(
    screen.queryByRole("textbox", {
      name: messages["settings.shortcut_search"],
    }),
  ).toBeNull();
});

test("model download flushes nested OCR credentials and preserves all settings", async () => {
  const state = setup();
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const model = await screen.findByRole("textbox", { name: "Vision model" });
  fireEvent.change(model, { target: { value: "new-vision" } });
  fireEvent.click(screen.getByRole("button", { name: "Download models" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.models", { cancel: false }),
  );
  const calls = vi.mocked(call).mock.calls;
  const saved = calls.findIndex(([method]) => method === "settings.patch");
  const downloaded = calls.findIndex(([method]) => method === "ocr.models");
  expect(saved).toBeGreaterThanOrEqual(0);
  expect(saved).toBeLessThan(downloaded);
  expect(state.settings.ocr.openai).toMatchObject({
    url: "http://localhost:8080/v1",
    api_key: "saved-key",
    model: "new-vision",
  });
  expect(state.settings.ocr.display).toBe("position");
  expect(
    screen.getByText("The selected image is sent to the chosen OCR service."),
  ).toBeTruthy();
});

test("local model resources belong to the selected recognition service", async () => {
  setup("local");
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const resources = screen.getByRole("region", { name: "PP-OCRv6 Small" });
  const service = screen
    .getByRole("heading", { name: "Recognition service", level: 2 })
    .closest("section")!;
  expect(service.contains(resources)).toBe(true);
  expect(within(resources).getByText("Detection model")).toBeTruthy();
  expect(within(resources).getByText("Recognition model")).toBeTruthy();
  expect(
    screen.queryByRole("heading", { name: "PP-OCRv6 Small", level: 2 }),
  ).toBeNull();
});

test("already prepared models still report completion after clicking download", async () => {
  setup("local");
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const previous = vi.mocked(call).getMockImplementation()!;
  const ready = await call("ocr.status");
  ready.models = { ...ready.models, det_ready: true, rec_ready: true };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "ocr.models") ready.models.phase = "ready";
    if (method === "ocr.models" || method === "ocr.status")
      return { ...ready } as never;
    return previous(method, params);
  });
  fireEvent.click(screen.getByRole("button", { name: "Download models" }));
  const feedback = await screen.findByText("Models ready to use");
  expect(feedback.closest('[role="status"]')).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Download models" }),
  ).toHaveProperty("disabled", false);
});

test("verification immediately shows progress and retains success from the status event", async () => {
  const { client } = setup("local", true);
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const previous = vi.mocked(call).getMockImplementation()!;
  const state = await call("ocr.status");
  let release!: () => void;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "ocr.models") {
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      state.models = { ...state.models, running: true, phase: "verifying" };
    }
    if (method === "ocr.models" || method === "ocr.status")
      return { ...state } as never;
    return previous(method, params);
  });
  fireEvent.click(screen.getByRole("button", { name: "Verify integrity" }));
  await waitFor(() => expect(release).toBeTypeOf("function"));
  expect(
    screen
      .getByRole("button", { name: "Verifying…" })
      .getAttribute("aria-busy"),
  ).toBe("true");
  expect(screen.getByRole("button", { name: "Exit OCR" })).toHaveProperty(
    "disabled",
    false,
  );
  await act(async () => release());
  expect(await screen.findByRole("button", { name: "Cancel" })).toHaveProperty(
    "disabled",
    false,
  );
  state.models = {
    ...state.models,
    running: false,
    phase: "verified",
    det_ready: true,
    rec_ready: true,
  };
  act(() => client.setQueryData(["ocr-status"], { ...state }));
  expect(await screen.findByText("Integrity check passed")).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "Verify integrity" }),
  ).toHaveProperty("disabled", false);
});

test.each(["cancelled", "error"] as const)(
  "model %s feedback never reports success and allows retry",
  async (phase) => {
    setup("local");
    fireEvent.click(
      await screen.findByRole("tab", { name: "Recognition service" }),
    );
    const previous = vi.mocked(call).getMockImplementation()!;
    const state = await call("ocr.status");
    state.models = {
      ...state.models,
      phase,
      error: phase === "error" ? "Model download failed" : "",
    };
    vi.mocked(call).mockImplementation(async (method, params) => {
      if (method === "ocr.models" || method === "ocr.status")
        return { ...state } as never;
      return previous(method, params);
    });
    fireEvent.click(screen.getByRole("button", { name: "Download models" }));
    await screen.findByText(
      phase === "error"
        ? "Model download failed"
        : "Model preparation cancelled",
    );
    expect(screen.queryByText("Models ready to use")).toBeNull();
    expect(screen.queryByText("Integrity check passed")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Download models" }),
    ).toHaveProperty("disabled", false);
  },
);

test("cancelling model preparation ignores unfinished numeric edits", async () => {
  const { client } = setup("local", true);
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const state = await call("ocr.status");
  state.models = {
    ...state.models,
    running: true,
    phase: "preparing",
    kind: "det",
    done: 1048576,
    total: 2097152,
  };
  act(() => client.setQueryData(["ocr-status"], state));
  expect((await screen.findByRole("progressbar")).getAttribute("value")).toBe(
    "1048576",
  );
  fireEvent.change(
    screen.getByRole("spinbutton", { name: "OCR timeout (seconds)" }),
    { target: { value: "" } },
  );
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.models", { cancel: true }),
  );
  expect(
    vi
      .mocked(call)
      .mock.calls.some(
        ([method]) => method === "settings.patch" || method === "ocr.control",
      ),
  ).toBe(false);
});

test("detector-only completion does not mark an unprepared local recognizer ready", async () => {
  const { client } = setup("local");
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const state = await call("ocr.status");
  state.models = {
    ...state.models,
    phase: "verified",
    det_ready: true,
    rec_ready: false,
  };
  act(() => client.setQueryData(["ocr-status"], state));
  const resources = screen.getByRole("region", { name: "PP-OCRv6 Small" });
  await waitFor(() =>
    expect(within(resources).getAllByText("Not downloaded")).toHaveLength(1),
  );
  expect(screen.queryByText("Integrity check passed")).toBeNull();
  expect(
    screen.getByRole("button", { name: "Download models" }),
  ).toHaveProperty("disabled", false);
});

test("the single capture entry always starts continuous OCR", async () => {
  setup("local");
  fireEvent.click(
    await screen.findByRole("button", { name: "Capture & translate" }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.start", { automatic: true }),
  );
  expect(
    screen.queryByRole("button", { name: "Automatic recognition" }),
  ).toBeNull();
});

test("capture reselects the existing region and keeps one primary entry", async () => {
  setup("local", true);
  fireEvent.click(
    await screen.findByRole("button", { name: "Capture & translate" }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.control", { action: "reselect" }),
  );
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "ocr.start"),
  ).toBe(false);
  expect(screen.queryByRole("button", { name: "Recognize once" })).toBeNull();
  expect(screen.queryByRole("button", { name: "More OCR actions" })).toBeNull();
});

test("slow model lookup and invalid settings never disable stop", async () => {
  setup("openai", true);
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const previous = vi.mocked(call).getMockImplementation()!;
  let release!: (models: string[]) => void;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "ocr.vision_models"
      ? new Promise((resolve) => {
          release = resolve as typeof release;
        })
      : previous(method, params),
  );
  fireEvent.click(screen.getByRole("button", { name: "Fetch models" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("ocr.vision_models"));
  fireEvent.change(
    screen.getByRole("spinbutton", { name: "OCR timeout (seconds)" }),
    { target: { value: "" } },
  );
  expect(
    screen.getByRole("spinbutton", { name: "OCR timeout (seconds)" }),
  ).toHaveProperty("value", "");
  fireEvent.click(screen.getByRole("button", { name: "Exit OCR" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.control", { action: "stop" }),
  );
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "settings.patch"),
  ).toBe(false);
  release([]);
});

test("display settings live on the region toolbar and do not create a main-window tab", async () => {
  setup();
  await screen.findByRole("tab", { name: "Use" });
  expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
    "Use",
    "Recognition service",
    "Test & tuning",
  ]);
  expect(screen.queryByRole("tab", { name: "Translation display" })).toBeNull();
  expect(
    screen.queryByRole("spinbutton", { name: "Maximum font size" }),
  ).toBeNull();
});

test("correcting a service draft preserves appearance settings changed on the region toolbar", async () => {
  const state = setup();
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const endpoint = screen.getByRole("textbox", {
    name: messages["ocr.endpoint"],
  });
  fireEvent.change(endpoint, { target: { value: "invalid-url" } });
  const style = {
    ...state.settings.ocr.style,
    inherit: false,
    color: "#123abc",
    max_size: 24,
  };
  act(() =>
    state.client.setQueryData(["application"], {
      ...state,
      settings: {
        ...state.settings,
        ocr: { ...state.settings.ocr, display: "position", style },
      },
    }),
  );
  fireEvent.change(endpoint, { target: { value: "https://example.test/v1" } });
  fireEvent.click(screen.getByRole("button", { name: "Download models" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.models", { cancel: false }),
  );
  expect(state.settings.ocr.display).toBe("position");
  expect(state.settings.ocr.style).toEqual(style);
  expect(state.settings.ocr.openai.url).toBe("https://example.test/v1");
});

test("leaving the test tab cancels its work while the normal session remains controllable", async () => {
  setup("local", true);
  fireEvent.click(await screen.findByRole("tab", { name: "Test & tuning" }));
  fireEvent.click(screen.getByRole("tab", { name: "Use" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("ocr.preview.cancel"));
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "ocr.control"),
  ).toBe(false);
  expect(screen.getByRole("button", { name: "Exit OCR" })).toHaveProperty(
    "disabled",
    false,
  );
});

test("stop cancels a start that is still waiting for settings to save", async () => {
  setup();
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const previous = vi.mocked(call).getMockImplementation()!;
  let release!: () => void;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "settings.patch")
      await new Promise<void>((resolve) => {
        release = resolve;
      });
    return previous(method, params);
  });
  fireEvent.change(screen.getByRole("textbox", { name: "Vision model" }), {
    target: { value: "new-model" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Capture & translate" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("settings.patch", expect.anything()),
  );
  fireEvent.click(screen.getByRole("button", { name: "Exit OCR" }));
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.control", { action: "stop" }),
  );
  await act(async () => release());
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "ocr.start"),
  ).toBe(false);
});

test("failed settings save retains credentials and blocks model preparation", async () => {
  setup();
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const previous = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "settings.patch") throw Error("disk full");
    return previous(method, params);
  });
  const model = await screen.findByRole("textbox", { name: "Vision model" });
  fireEvent.change(model, { target: { value: "unsaved" } });
  fireEvent.click(screen.getByRole("button", { name: "Download models" }));
  await screen.findByText("Error: disk full");
  expect(
    vi.mocked(call).mock.calls.some(([method]) => method === "ocr.models"),
  ).toBe(false);
  expect((model as HTMLInputElement).value).toBe("unsaved");
});

test("OCR is a sidebar page after translation and contributes no duplicate settings", async () => {
  const { modules: builtinModules } = await import("../builtin-plugins/pages");
  const ids = builtinModules.map((m) => m.id);
  expect(ids.indexOf("ocr")).toBe(ids.indexOf("translation") + 1);
  const ocr = builtinModules.find((m) => m.id === "ocr")!;
  expect(ocr.nav).not.toBe("hidden");
  expect(ocr.settings).toBeUndefined();
});

test("vision shows only detector preparation; dedicated cloud providers show no local models", async () => {
  setup();
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  await screen.findByText("Text detection model");
  expect(screen.queryByText("PP-OCRv6 Small")).toBeNull();
  expect(screen.queryByText("Recognition model")).toBeNull();
  cleanup();
  setup("baidu");
  await screen.findByText("Baidu OCR");
  expect(screen.queryByRole("button", { name: "Download models" })).toBeNull();
});

test("test tab never requests recognition automatically or clears input on unmount", async () => {
  setup();
  fireEvent.click(await screen.findByRole("tab", { name: "Test & tuning" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("ocr.preview.status"));
  expect(
    vi
      .mocked(call)
      .mock.calls.some(
        ([m]) => m === "ocr.preview.recognize" || m === "ocr.preview.translate",
      ),
  ).toBe(false);
  cleanup();
  expect(call).not.toHaveBeenCalledWith("ocr.preview.clear");
});

test("test images and results survive tab changes and page remounts until explicitly cleared", async () => {
  const { client, mount, unmount } = setup();
  const previous = vi.mocked(call).getMockImplementation()!;
  let preview = {
    id: "retained-test",
    image_revision: 1,
    busy: false,
    capturing: false,
    stale: false,
    stage: "ready",
    error: "",
    original: "data:image/png;base64,original",
    processed: "data:image/png;base64,processed",
    width: 200,
    height: 80,
    raw: [
      {
        id: "0",
        source: "hell0",
        polygon: [
          [0, 0],
          [100, 0],
          [100, 30],
          [0, 30],
        ],
        order: 0,
        confidence: 0.99,
      },
    ],
    blocks: [
      {
        id: "0",
        source: "hello",
        polygon: [
          [0, 0],
          [100, 0],
          [100, 30],
          [0, 30],
        ],
        order: 0,
        translation: "你好",
      },
    ],
    elapsed_ms: 4,
    image_difference: null,
    text_similarity: null,
  };
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "ocr.preview.clear") {
      preview = {
        ...preview,
        image_revision: 2,
        original: "",
        processed: "",
        width: 0,
        height: 0,
        raw: [],
        blocks: [],
      };
    }
    return method.startsWith("ocr.preview.")
      ? (structuredClone(preview) as never)
      : previous(method, params);
  });
  const openTest = async () => {
    fireEvent.click(await screen.findByRole("tab", { name: "Test & tuning" }));
    await screen.findByRole("textbox", { name: "Corrected text" });
    await waitFor(() =>
      expect(
        screen.getByRole("img", { name: messages["ocr.original_image"] }),
      ).toHaveProperty("src", preview.original),
    );
    expect(
      screen.getByRole("img", { name: messages["ocr.processed_image"] }),
    ).toHaveProperty("src", preview.processed);
    expect(
      screen.getByRole("textbox", { name: "Raw recognition" }),
    ).toHaveProperty("value", "1. hell0 (99.0%)");
    expect(
      screen.getByRole("textbox", { name: "Corrected text" }),
    ).toHaveProperty("value", "1. hello");
    expect(
      screen.getByRole("textbox", { name: messages["sdk.translation"] }),
    ).toHaveProperty("value", "1. 你好");
  };
  await openTest();
  fireEvent.click(screen.getByRole("tab", { name: "Recognition service" }));
  await openTest();
  fireEvent.click(screen.getByRole("tab", { name: "Use" }));
  await openTest();
  unmount();
  expect(call).not.toHaveBeenCalledWith("ocr.preview.clear");
  expect(client.getQueryData(["ocr-preview"])).toMatchObject({
    width: 200,
    blocks: preview.blocks,
  });
  mount();
  await openTest();

  fireEvent.click(
    screen.getByRole("button", { name: messages["ocr.clear_test"] }),
  );
  await waitFor(() =>
    expect(
      screen.queryByRole("textbox", { name: "Corrected text" }),
    ).toBeNull(),
  );
  expect(call).toHaveBeenCalledWith("ocr.preview.clear");
  expect(client.getQueryData(["ocr-preview"])).toMatchObject({
    width: 0,
    raw: [],
    blocks: [],
  });
  expect(
    vi
      .mocked(call)
      .mock.calls.some(
        ([method]) =>
          method === "ocr.preview.recognize" ||
          method === "ocr.preview.translate",
      ),
  ).toBe(false);
});

test("model list failure keeps manual model input available", async () => {
  setup();
  fireEvent.click(
    await screen.findByRole("tab", { name: "Recognition service" }),
  );
  const previous = vi.mocked(call).getMockImplementation()!;
  vi.mocked(call).mockImplementation((method, params) =>
    method === "ocr.vision_models"
      ? Promise.reject(Error("model endpoint offline"))
      : previous(method, params),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Fetch models" }));
  await screen.findByText("Error: model endpoint offline");
  const input = screen.getByRole("textbox", { name: "Vision model" });
  fireEvent.change(input, { target: { value: "manual-model" } });
  expect((input as HTMLInputElement).value).toBe("manual-model");
});

test("processing preview pixels never invokes cloud recognition or translation", async () => {
  setup();
  const previous = vi.mocked(call).getMockImplementation()!;
  const image = {
    id: "test",
    busy: false,
    stage: "ready",
    error: "",
    original: "data:image/png;base64,",
    processed: "data:image/png;base64,",
    width: 200,
    height: 80,
    raw: [
      {
        id: "0",
        source: "hell0",
        polygon: [
          [0, 0],
          [100, 0],
          [100, 30],
          [0, 30],
        ],
        order: 0,
        confidence: 0.99,
      },
    ],
    blocks: [
      {
        id: "0",
        source: "hello",
        polygon: [
          [0, 0],
          [100, 0],
          [100, 30],
          [0, 30],
        ],
        order: 0,
        translation: "你好",
      },
    ],
    elapsed_ms: 4,
    image_difference: null,
    text_similarity: null,
  };
  vi.mocked(call).mockImplementation((method, params) =>
    method.startsWith("ocr.preview.")
      ? Promise.resolve(image as never)
      : previous(method, params),
  );
  fireEvent.click(await screen.findByRole("tab", { name: "Test & tuning" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("ocr.preview.process"));
  const panel = screen.getByRole("tabpanel", { name: "Test & tuning" });
  const raw = within(panel).getByRole("textbox", { name: "Raw recognition" });
  const corrected = within(panel).getByRole("textbox", {
    name: "Corrected text",
  });
  const translation = within(panel).getByRole("textbox", {
    name: messages["sdk.translation"],
  });
  expect((raw as HTMLTextAreaElement).value).toBe("1. hell0 (99.0%)");
  expect((corrected as HTMLTextAreaElement).value).toBe("1. hello");
  expect((translation as HTMLTextAreaElement).value).toBe("1. 你好");
  expect((corrected as HTMLTextAreaElement).readOnly).toBe(true);
  expect((translation as HTMLTextAreaElement).readOnly).toBe(true);
  fireEvent.click(within(panel).getByText("Image processing"));
  vi.mocked(call).mockClear();
  fireEvent.change(
    within(panel).getByRole("spinbutton", { name: "Contrast" }),
    { target: { value: "1.5" } },
  );
  await waitFor(() => expect(call).toHaveBeenCalledWith("ocr.preview.process"));
  expect(
    vi
      .mocked(call)
      .mock.calls.some(
        ([method]) =>
          method === "ocr.preview.recognize" ||
          method === "ocr.preview.translate",
      ),
  ).toBe(false);
  fireEvent.click(
    within(panel).getByRole("button", { name: "Test recognition" }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.preview.recognize"),
  );
  fireEvent.click(
    within(panel).getByRole("button", { name: "Test translation" }),
  );
  await waitFor(() =>
    expect(call).toHaveBeenCalledWith("ocr.preview.translate"),
  );
});

test("text rules and filters save edits, ordering, enablement and deletion", async () => {
  const state = setup();
  fireEvent.click(await screen.findByRole("tab", { name: "Test & tuning" }));
  fireEvent.click(screen.getByText(messages["ocr.text_rules"]));
  const add = screen.getByRole("button", { name: messages["ocr.add_rule"] });
  const rule = (index: number) =>
    within(screen.getByRole("group", { name: `Replacement rules ${index}` }));

  fireEvent.click(add);
  fireEvent.change(rule(1).getByRole("textbox", { name: "Find text" }), {
    target: { value: "hell0" },
  });
  fireEvent.change(rule(1).getByRole("textbox", { name: "Replace with" }), {
    target: { value: "hello" },
  });
  fireEvent.click(add);
  fireEvent.change(rule(2).getByRole("textbox", { name: "Find text" }), {
    target: { value: "w0rld" },
  });
  fireEvent.change(rule(2).getByRole("textbox", { name: "Replace with" }), {
    target: { value: "world" },
  });
  fireEvent.click(
    rule(2).getByRole("switch", { name: messages["ocr.rule_enabled"] }),
  );
  fireEvent.click(
    rule(2).getByRole("button", { name: messages["ocr.move_up"] }),
  );
  fireEvent.change(
    screen.getByRole("textbox", { name: messages["ocr.ignore"] }),
    {
      target: { value: "Skip\nLoading" },
    },
  );
  fireEvent.change(
    screen.getByRole("spinbutton", { name: messages["ocr.min_length"] }),
    {
      target: { value: "3" },
    },
  );
  await waitFor(() =>
    expect(state.settings.ocr.text).toEqual({
      rules: [
        { enabled: false, source: "w0rld", replacement: "world" },
        { enabled: true, source: "hell0", replacement: "hello" },
      ],
      ignore: ["Skip", "Loading"],
      min_length: 3,
    }),
  );

  fireEvent.click(
    rule(1).getByRole("button", { name: messages["sdk.remove"] }),
  );
  await waitFor(() =>
    expect(state.settings.ocr.text.rules).toEqual([
      { enabled: true, source: "hell0", replacement: "hello" },
    ]),
  );
  expect(
    vi
      .mocked(call)
      .mock.calls.some(
        ([method]) =>
          method === "ocr.preview.recognize" ||
          method === "ocr.preview.translate",
      ),
  ).toBe(false);
});
