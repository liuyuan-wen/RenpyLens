// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import {
  PluginProvider,
  SettingsForm,
  useCommand,
  usePlugin,
} from "@renpylens/web-sdk/react";
import { createHost, type Host, type Definition } from "@renpylens/web-sdk";
import { SaveRegistry } from "./features";

afterEach(cleanup);
beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  });
});
const definition: Definition = {
  settings: [{ id: "name", type: "text", label: "Name", default: "old" }],
  commands: [{ id: "run", name: "Run" }],
  panel: {
    id: "test",
    name: "Test",
    capabilities: ["settings.read", "settings.write", "commands.run"],
    content: [],
  },
};
function fixture() {
  let values: Record<string, unknown> = { name: "old" };
  const patch = vi.fn(async (fields) => ({
    values: (values = { ...values, ...fields }),
    options: {},
  }));
  const run = vi.fn(async () => ({
    id: "task",
    state: "running",
    progress: 0,
    total: 0,
    message: "",
  }));
  const host = {
    context: async () => ({

      plugin_id: "test",
      theme: "light",
      locale: "en_US",
      scope: { game_id: "g", target_lang: "en", generation: 1 },
    }),
    describe: async () => definition,
    settings: { get: async () => ({ values, options: {} }), patch },
    tasks: {
      get: async () => ({
        id: "",
        state: "idle",
        progress: 0,
        total: 0,
        message: "",
      }),
    },
    commands: { run },
    subscribe: async () => () => {},
    followTheme: async (callback: any) => {
      callback(await host.context());
      return () => {};
    },
  } as unknown as Host;
  return { host, patch, run };
}
test("settings remain drafts until flush, failed writes retain edits and block commands", async () => {
  const { host, patch, run } = fixture();
  let flush: (() => Promise<boolean>) | null = null;
  function Execute() {
    const command = useCommand();
    return <button onClick={() => void command.run("run")}>Run</button>;
  }
  render(
    <PluginProvider
      host={host}
      definition={definition}
      registerSave={(callback) => {
        flush = callback;
      }}
    >
      <SettingsForm />
      <Execute />
    </PluginProvider>,
  );
  const input = await screen.findByRole("textbox", { name: "Name" });
  fireEvent.change(input, { target: { value: "edited" } });
  expect(patch).not.toHaveBeenCalled();
  patch.mockRejectedValueOnce(new Error("disk full"));
  fireEvent.click(screen.getByText("Run"));
  await screen.findByText("Error: disk full");
  expect(run).not.toHaveBeenCalled();
  expect((input as HTMLInputElement).value).toBe("edited");
  await act(async () => {
    expect(await flush!()).toBe(true);
  });
  expect(patch).toHaveBeenLastCalledWith({ name: "edited" }, {});
});
test("an edit during an in-flight save is flushed afterwards", async () => {
  const { host, patch } = fixture();
  let flush: (() => Promise<boolean>) | null = null,
    resolve: (value: any) => void = () => {};
  render(
    <PluginProvider
      host={host}
      definition={definition}
      registerSave={(callback) => {
        flush = callback;
      }}
    >
      <SettingsForm />
    </PluginProvider>,
  );
  const input = await screen.findByRole("textbox", { name: "Name" });
  patch.mockImplementationOnce(
    () =>
      new Promise((done) => {
        resolve = done;
      }),
  );
  fireEvent.change(input, { target: { value: "first" } });
  let saving: Promise<boolean>;
  act(() => {
    saving = flush!();
  });
  fireEvent.change(input, { target: { value: "second" } });
  await act(async () => {
    resolve({ values: { name: "first" }, options: {} });
    await saving;
  });
  expect(patch).toHaveBeenLastCalledWith({ name: "second" }, {});
  expect((input as HTMLInputElement).value).toBe("second");
});
test("context updates retain identity and subscriptions are disposed", async () => {
  const events = new Map<string, (event: any) => void>(),
    off = vi.fn();
  const host = createHost(
    async () => ({

      plugin_id: "stable",
      theme: "light",
      locale: "en_US",
      scope: { game_id: "g", target_lang: "en", generation: 1 },
    }),
    async (name, callback) => {
      events.set(name, callback);
      return off;
    },
  );
  const contexts: any[] = [];
  const dispose = await host.followTheme((context) => contexts.push(context));
  events.get("plugin-context")!({
    payload: { theme: "dark", locale: "zh_CN" },
  });
  expect(contexts[1].plugin_id).toBe("stable");
  expect(contexts[1].plugin_id).toBe(contexts[0].plugin_id);
  expect(document.documentElement.dataset.theme).toBe("dark");
  dispose();
  expect(off).toHaveBeenCalledOnce();
});
test("save registry blocks leaving on failure and unregisters closed pages", async () => {
  const registry = new SaveRegistry(),
    second = vi.fn(async () => true);
  registry.register("first", async () => false);
  registry.register("second", second);
  expect(await registry.flush()).toBe(false);
  expect(second).not.toHaveBeenCalled();
  registry.register("first", null);
  expect(await registry.flush()).toBe(true);
  expect(second).toHaveBeenCalledOnce();
});

test("scope changes reject late tasks and supplied definitions update without losing drafts", async () => {
  const { host } = fixture();
  let update: (value: any) => void = () => {},
    event: (value: any) => void = () => {};
  host.followTheme = async (callback) => {
    update = callback!;
    callback!(await host.context());
    return () => {};
  };
  host.subscribe = async (callback) => {
    event = callback;
    return () => {};
  };
  function State() {
    const { task } = usePlugin();
    return <output>{task.id || "idle"}</output>;
  }
  const registerSave = () => {};
  const view = render(
    <PluginProvider
      host={host}
      definition={definition}
      registerSave={registerSave}
    >
      <SettingsForm />
      <State />
    </PluginProvider>,
  );
  await screen.findByRole("textbox", { name: "Name" });
  const old = await host.context();
  await act(async () =>
    update({ ...old, scope: { ...old.scope, generation: 2 } }),
  );
  await act(async () =>
    event({
      method: "task",
      params: { id: "late", state: "completed", scope: old.scope },
    }),
  );
  expect(screen.getByRole("status").textContent).toBe("idle");
  view.rerender(
    <PluginProvider
      host={host}
      definition={{
        ...definition,
        settings: [{ ...definition.settings[0], label: "Updated name" }],
      }}
      registerSave={registerSave}
    >
      <SettingsForm />
      <State />
    </PluginProvider>,
  );
  await screen.findByRole("textbox", { name: "Updated name" });
});
