// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { clearMocks, mockIPC, mockWindows } from "@tauri-apps/api/mocks";
import { call, listenNative, subscribe } from "./api";

afterEach(clearMocks);

test("aborted requests cancel the matching native request and discard late results", async () => {
  const commands: Array<[string, any]> = [];
  let finish: (value: unknown) => void = () => {};
  mockIPC((command, args) => {
    commands.push([command, args]);
    if (command === "core_call") return new Promise((resolve) => { finish = resolve; });
  });
  const controller = new AbortController();
  const request = call("games.details", { work_id: "one" }, { signal: controller.signal });
  const rejected = expect(request).rejects.toHaveProperty("name", "AbortError");
  controller.abort();
  expect(commands[1]).toEqual(["core_cancel", { requestId: commands[0][1].requestId }]);
  finish({ title: "Late result" });
  await rejected;
  expect(commands.filter(([command]) => command === "core_call")).toHaveLength(1);
});

test("a request cancelled before dispatch never reaches the host", async () => {
  const invoked = vi.fn();
  mockIPC(invoked);
  const controller = new AbortController();
  controller.abort();
  await expect(call("state.get", {}, { signal: controller.signal })).rejects.toHaveProperty("name", "AbortError");
  expect(invoked).not.toHaveBeenCalled();
});

function events() {
  type Listener = {
    event: string;
    target: { kind: string; label?: string };
    handler: number;
  };
  const listeners = new Map<number, Listener>();
  let next = 1;
  mockIPC((command, args) => {
    if (command === "plugin:event|listen") {
      const id = next++;
      listeners.set(id, args as unknown as Listener);
      return id;
    }
    if (command === "plugin:event|unlisten")
      listeners.delete((args as { eventId: number }).eventId);
  });
  return (event: string, label: string | null, payload: unknown) => {
    for (const [id, listener] of listeners) {
      if (
        listener.event === event &&
        (!label ||
          listener.target.kind === "Any" ||
          listener.target.label === label)
      ) {
        (window as any).__TAURI_INTERNALS__.runCallback(listener.handler, {
          event,
          id,
          payload,
        });
      }
    }
  };
}

test("workbench lifecycle and navigation events reach only their target window", async () => {
  const emit = events();
  const main = vi.fn(),
    workbench = vi.fn();
  mockWindows("main");
  const stopMain = await listenNative("workbench-detached", main);
  mockWindows("workbench");
  const stopWorkbench = await listenNative("workbench-detached", workbench);
  const navigate = vi.fn();
  const stopNavigate = await listenNative("navigate", navigate);

  emit("workbench-detached", "main", null);
  emit("navigate", "main", "application");
  expect(main).toHaveBeenCalledOnce();
  expect(workbench).not.toHaveBeenCalled();
  expect(navigate).not.toHaveBeenCalled();

  await stopWorkbench();
  emit("workbench-detached", "workbench", null);
  expect(workbench).not.toHaveBeenCalled();
  await stopMain();
  await stopNavigate();
});

test("core events are delivered once per target and global disconnect reaches both windows", async () => {
  const emit = events();
  const main = vi.fn(),
    workbench = vi.fn();
  mockWindows("main");
  const stopMain = await subscribe(main);
  mockWindows("workbench");
  const stopWorkbench = await subscribe(workbench);
  const task = { id: "scan", state: "running" };
  emit("core-event", "main", { method: "task", params: task });
  emit("core-event", "workbench", { method: "task", params: task });
  expect(main.mock.calls).toEqual([["task", task]]);
  expect(workbench.mock.calls).toEqual([["task", task]]);

  emit("core-event", null, { method: "disconnected", params: {} });
  expect(main).toHaveBeenLastCalledWith("disconnected", {});
  expect(workbench).toHaveBeenLastCalledWith("disconnected", {});
  await stopMain();
  await stopWorkbench();
});
