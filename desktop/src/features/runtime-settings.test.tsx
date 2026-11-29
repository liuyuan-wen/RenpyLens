// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { UiProvider } from "@renpylens/ui";
import { RuntimeSettings } from "./runtime-settings";
import { call } from "../api";
import messages from "../../../assets/locales/en_US.json";

vi.mock("../api", () => ({ call: vi.fn(), native: {} }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function showRecovery() {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><UiProvider>
    <RuntimeSettings recovery />
  </UiProvider></QueryClientProvider>);
}

test.each([false,true])("recovery cannot enable an unentitled advanced plugin with saved enabled=%s",async (enabled)=>{
  const owner="renpylens-embedded.mode";
  vi.mocked(call).mockImplementation(async(method)=>{
    if(method==="state.get")return {messages} as never;
    if(method==="plugins.runtime")return {providers:{},feature_access:{[owner]:{allowed:false,reason:"MEMBERSHIP_REQUIRED",required_tier:"plus"}}} as never;
    if(method==="plugins.list")return [{id:owner,name:"Embedded translation",enabled}] as never;
    throw Error(`Unexpected command: ${method}`);
  });
  showRecovery();
  const toggle=await screen.findByRole("switch",{name:"Embedded translation"});
  await waitFor(()=>expect(toggle).toHaveProperty("disabled",!enabled));
  expect(toggle.getAttribute("aria-checked")).toBe(String(enabled));
  fireEvent.click(toggle);
  if (enabled) await waitFor(()=>expect(call).toHaveBeenCalledWith("plugins.configure", {plugin_id:owner, values:{enabled:false}}));
  else expect(vi.mocked(call).mock.calls.some(([method])=>method==="plugins.configure")).toBe(false);
});

test("a failed font module can recover without changing its settings or requiring a restart", async () => {
  let failed = true;
  vi.mocked(call).mockImplementation(async (method) => {
    if (method === "state.get") return { messages } as never;
    if (method === "plugins.runtime") return { providers: {}, recovery: failed ? "Module unavailable" : "" } as never;
    if (method === "plugins.list") return [{ id: "renpylens.fonts", name: "Fonts", enabled: true,
      restart_required: false, error: failed ? "Missing dependency" : "" }] as never;
    if (method === "plugins.reload") { failed = false; return [] as never; }
    throw Error(`Unexpected command: ${method}`);
  });
  showRecovery();
  fireEvent.click(await screen.findByRole("button", { name: messages["plugins.reload"] }));
  await waitFor(() => expect(screen.queryByText("Missing dependency")).toBeNull());
  expect(call).toHaveBeenCalledWith("plugins.reload", { plugin_id: "renpylens.fonts" });
  expect(screen.getByRole("switch", { name: "Fonts" }).getAttribute("aria-checked")).toBe("true");
  expect(screen.queryByText(messages["plugins.restart"])).toBeNull();
  expect(vi.mocked(call).mock.calls.some(([method]) => method === "plugins.configure")).toBe(false);
});

test("a failed reload keeps recovery available and restart-only modules have no reload button", async () => {
  vi.mocked(call).mockImplementation(async (method) => {
    if (method === "state.get") return { messages } as never;
    if (method === "plugins.runtime") return { providers: {}, recovery: "Module unavailable" } as never;
    if (method === "plugins.list") return [
      { id: "renpylens.fonts", name: "Fonts", enabled: true, restart_required: false, error: "Font failure" },
      { id: "renpylens.settings", name: "Settings", enabled: true, restart_required: true, error: "Settings failure" },
    ] as never;
    if (method === "plugins.reload") throw Error("Dependency still unavailable");
    throw Error(`Unexpected command: ${method}`);
  });
  showRecovery();
  const reload = await screen.findByRole("button", { name: messages["plugins.reload"] });
  expect(screen.getAllByRole("button", { name: messages["plugins.reload"] })).toHaveLength(1);
  fireEvent.click(reload);
  await screen.findByText("Error: Dependency still unavailable");
  await waitFor(() => expect(reload).toHaveProperty("disabled", false));
  expect(screen.getByText("Font failure")).toBeTruthy();
});

test("recovery operations cannot submit overlapping changes while a binding save is pending", async () => {
  let finish!: () => void;
  vi.mocked(call).mockImplementation(async (method) => {
    if (method === "state.get") return { messages } as never;
    if (method === "plugins.runtime") return { providers: {}, bindings: {} } as never;
    if (method === "plugins.list") return [{ id: "author.tool", name: "Tool", enabled: true }] as never;
    if (method === "plugins.bindings") {
      await new Promise<void>((resolve) => { finish = resolve; });
      return {} as never;
    }
    return {} as never;
  });
  showRecovery();
  const save = await screen.findByRole("button", { name: messages["plugins.bindings.save"] });
  fireEvent.click(save);
  await waitFor(() => expect(call).toHaveBeenCalledWith("plugins.bindings", { bindings: {} }));
  expect(save).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: messages["plugins.bindings.discard"] })).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: messages["plugins.install"] })).toHaveProperty("disabled", true);
  expect(screen.getByRole("switch", { name: "Tool" })).toHaveProperty("disabled", true);
  finish();
  await waitFor(() => expect(save).toHaveProperty("disabled", false));
});

test("discarding binding changes restores the active provider instead of retaining a stale draft", async () => {
  let pending: Record<string, string> | null = null;
  vi.mocked(call).mockImplementation(async (method) => {
    if (method === "state.get") return { messages } as never;
    if (method === "plugins.runtime") return { providers: { translation: ["renpylens.translation", "author.alternative"] },
      bindings: { translation: "renpylens.translation" }, pending } as never;
    if (method === "plugins.list") return [] as never;
    if (method === "plugins.discard_bindings") { pending = null; return {} as never; }
    return {} as never;
  });
  showRecovery();
  const provider = await screen.findByRole("combobox", { name: messages["plugins.service.translation"] });
  // Unsaved local choices must be discarded along with server-side pending bindings.
  fireEvent.keyDown(provider, { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name: "author.alternative" }));
  fireEvent.click(screen.getByRole("button", { name: messages["plugins.bindings.discard"] }));
  await waitFor(() => expect(provider.textContent).toContain("renpylens.translation"));
});
