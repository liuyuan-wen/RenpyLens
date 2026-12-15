import { invoke, convertFileSrc } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { ServiceError } from "@renpylens/web-sdk";
import type { CommandName, CommandParams, CommandResults, DesktopEvent, NativeEventPayloads, WindowActionParams, WindowActionResults } from "../../packages/protocol/index";

declare global {
  interface Window {
    __RENPYLENS_TEST_RPC__?: (
      method: string,
      params: unknown,
    ) => Promise<unknown>;
  }
}
export class CoreError extends ServiceError {
  constructor(value: unknown) {
    super(value);
  }
}
export function updateReason(error: unknown): string {
  if (error instanceof ServiceError) {
    const details = error.details as { reason?: string } | null;
    return details?.reason || error.message;
  }
  return error instanceof Error ? error.message : String(error);
}
export async function call<K extends CommandName>(
  method: K,
  params: CommandParams[K] = {} as CommandParams[K],
  options: { signal?: AbortSignal } = {},
): Promise<CommandResults[K]> {
  const { signal } = options;
  signal?.throwIfAborted();
  if (import.meta.env.DEV && window.__RENPYLENS_TEST_RPC__) {
    const result = await window.__RENPYLENS_TEST_RPC__(method, params);
    signal?.throwIfAborted();
    return result as CommandResults[K];
  }
  const requestId = crypto.randomUUID();
  const cancel = () => { void invoke("core_cancel", { requestId }).catch(() => {}); };
  signal?.addEventListener("abort", cancel, { once: true });
  try {
    const result = await invoke<CommandResults[K]>("core_call", { method, params, requestId });
    signal?.throwIfAborted();
    return result;
  } catch (error) {
    signal?.throwIfAborted();
    throw new CoreError(error);
  } finally {
    signal?.removeEventListener("abort", cancel);
  }
}
export function subscribe(callback: (...event: DesktopEvent) => void) {
  if (import.meta.env.DEV && window.__RENPYLENS_TEST_RPC__)
    return Promise.resolve(() => {});
  return getCurrentWindow().listen<{ method: string; params: unknown }>(
    "core-event",
    (event) =>
      callback(...([event.payload.method, event.payload.params] as DesktopEvent)),
  );
}
export function listenNative<K extends keyof NativeEventPayloads>(
  name: K, callback: (event: { payload: NativeEventPayloads[K] }) => void,
) {
  return getCurrentWindow().listen<NativeEventPayloads[K]>(name, callback);
}
export const native = {
  imageUrl(path: string) {
    return path ? convertFileSrc(path, "rl-media") : "";
  },
  async chooseFile(
    options: {
      directory?: boolean;
      multiple?: boolean;
      save?: boolean;
      title?: string;
      filters?: Array<{ name: string; extensions: string[] }>;
    } = {},
  ) {
    const { open, save } = await import("@tauri-apps/plugin-dialog");
    return options.save ? save(options) : open({ multiple: false, ...options });
  },
  window<K extends keyof WindowActionParams>(
    action: K,
    ...args: null extends WindowActionParams[K] ? [value?: WindowActionParams[K]] : [value: WindowActionParams[K]]
  ): Promise<WindowActionResults[K]> {
    return invoke<WindowActionResults[K]>("window_action", { action, value: args[0] });
  },
  open(url: string) {
    return invoke<void>("open_external", { url });
  },
  pluginWindow(pluginId: string, windowId: string, context?: Record<string, unknown>) {
    return invoke<void>("plugin_window", { pluginId, windowId, context });
  },
};
