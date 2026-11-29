// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { UiProvider } from "@renpylens/ui";
import { SettingsProvider } from "../state";
import { call } from "../api";
import FontSettings, { GameFontsPanel, fontCategories } from "./fonts";
import messages from "../../../assets/locales/en_US.json";

vi.mock("../api", () => ({ call: vi.fn() }));
vi.mock("../components/FontPicker", () => ({ default: ({ onChoose }: { onChoose: (font: object) => void }) =>
  <button onClick={() => onChoose({ family: "Local face", style: "Bold" })}>Choose test face</button> }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });
beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });

function setup(content: React.ReactNode, gameSample = "Actual source") {
  const state = { messages, translation_languages: ["English", "日本語"],
    settings: { target_lang: "English", font_adaptation: { enabled: false, overrides: {} } } };
  const presets = Object.fromEntries(fontCategories.map(category => [category, {
    name: "Preset " + category, ready: false, missing_bytes: 1024, preview: "data:image/png;base64,fixed-" + category,
    substitute: false, weight: 400, assets: [{ id: category, name: "Asset", size: 1024, ready: false, source: "official", license: "OFL-1.1", version: "1" }],
  }]));
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return state as never;
    if (method === "settings.patch") { Object.assign(state.settings, (params as { fields: object }).fields); return { values: state.settings } as never; }
    if (method === "fonts.catalog") return { id: (params as { target_lang: string }).target_lang === "日本語" ? "ja" : "en", presets } as never;
    if (method === "fonts.status") return [] as never;
    if (method === "fonts.download") return { id: "download" } as never;
    if (method === "fonts.preview") return { image: "data:image/png;base64,native", text: "Native sample", ready: true } as never;
    if (method === "fonts.check") return { available: true, ready: true, missing: 0 } as never;
    if (method === "fonts.game_fonts") return [{ id: "fingerprint:0", family: "Source face", style: "Regular", sample: gameSample, available: true, category: "fantasy", confident: true, override: "" }] as never;
    return {} as never;
  });
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={query}><UiProvider text={key => key}>
    <SettingsProvider>{content}</SettingsProvider></UiProvider></QueryClientProvider>);
  return state;
}

test("disabled adaptation still manages downloads and uses fixed previews until ready", async () => {
  setup(<FontSettings />);
  await screen.findByText("Preset sans");
  expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false");
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "fonts.preview")).toHaveLength(0);
  expect(screen.getByAltText("Preset sans").getAttribute("src")).toContain("fixed-sans");
  fireEvent.click(screen.getByRole("button", { name: /Download language fonts/ }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("fonts.download", { target_lang: "English", category: "" }));
  expect(vi.mocked(call).mock.calls.filter(([method]) => method === "settings.patch")).toHaveLength(0);
});

test("local face selection changes only the managed language and category", async () => {
  setup(<FontSettings />);
  await screen.findByText("Preset sans");
  fireEvent.keyDown(screen.getByRole("combobox", { name: "Target language" }), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name: "日本語" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("fonts.catalog", { target_lang: "日本語" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Choose local font" })[0]);
  fireEvent.click(screen.getByRole("button", { name: "Choose test face" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", { fields: { font_adaptation: {
    enabled: false, overrides: { ja: { sans: { family: "Local face", style: "Bold" } } },
  } } }));
  await screen.findByText("Local face · Bold");
  await waitFor(() => expect(call).toHaveBeenCalledWith("fonts.preview", { target_lang: "日本語", category: "sans" }));
  fireEvent.click(screen.getByRole("button", { name: "Restore preset" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("settings.patch", { fields: { font_adaptation: { enabled: false, overrides: { ja: {} } } } }));
  expect(vi.mocked(call).mock.calls.some(([method, params]) => method === "settings.patch" && "target_lang" in ((params as { fields: object }).fields))).toBe(false);
});

test("game classification uses its fingerprint and keeps original and translated previews separate", async () => {
  setup(<GameFontsPanel game="game" active />);
  await screen.findByText("Source face Regular");
  expect(call).toHaveBeenCalledWith("fonts.preview", { game_id: "game", font_id: "fingerprint:0", category: "fantasy", target_lang: "English", original: true, text: "Actual source" });
  fireEvent.keyDown(screen.getByRole("combobox"), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name: "Pixel" }));
  await waitFor(() => expect(call).toHaveBeenCalledWith("fonts.classify", { game_id: "game", id: "fingerprint:0", category: "pixel" }));
});

test("an unused fallback face does not display invented original text", async () => {
  setup(<GameFontsPanel game="game" active />, "");
  await screen.findByText("Source face Regular");
  await waitFor(() => expect(call).toHaveBeenCalledWith("fonts.preview", {
    game_id: "game", font_id: "fingerprint:0", category: "fantasy", target_lang: "English",
  }));
  expect(vi.mocked(call).mock.calls.some(([method, params]) => method === "fonts.preview" && (params as { original?: boolean }).original)).toBe(false);
});
