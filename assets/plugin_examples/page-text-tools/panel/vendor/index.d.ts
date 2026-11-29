export interface Scope {
  game_id: string;
  target_lang: string;
  generation: number;
}
export { ServiceError } from './errors';
export type { PluginField, PluginPage, UiNode, PluginCommand } from "./schema";
import type {
  PluginField,
  PluginPage,
  PluginCommand,
  PluginContext,
} from "./schema";
import type { ServiceClient, ServiceName } from './services';
import type { EventName, ServiceEvents } from './services';
export type { ServiceClient, ServiceName, ServiceParams, ServiceResults } from './services';
export type Context = PluginContext;
export type Task = import("./schema").PluginTask;
export type PluginUi = import("./schema").PluginUi;
export type PluginEvent = import("./schema").PluginEvent;
export interface Definition {
  settings: PluginField[];
  commands: PluginCommand[];
  panel: PluginPage;
}
export interface SettingsSnapshot {
  values: Record<string, unknown>;
  options: Record<string, string[]>;
}
export interface Entry {
  id: string;
  source: string;
  translation: string;
  speaker: string;
  entry_type: string;
  is_manual: boolean;
  version: string;
}
export interface Result {
  id: string;
  source: string;
  translation: string;
}
export interface Preview {
  id: string;
  scope: Scope;
  entries: Array<Result & { valid: boolean }>;
}
export const host: {
  events: { subscribe<K extends EventName>(name: K, callback: (payload: ServiceEvents[K]) => void): Promise<() => void> };
  services: { require<S extends ServiceName>(service: S): ServiceClient<S> };
  onClose(callback: () => boolean | void | Promise<boolean | void>): Promise<() => void>;
  onPrepare(callback: () => boolean | void | Promise<boolean | void>): Promise<() => void>;
  guardClose(enabled: boolean): Promise<void>;
  close(): Promise<void>;
  context(): Promise<Context>;
  describe(): Promise<Definition>;
  settings: {
    get(): Promise<SettingsSnapshot>;
    patch(
      fields: Record<string, unknown>,
      options?: Record<string, string[]>,
    ): Promise<SettingsSnapshot>;
  };
  tasks: {
    results(
      taskId: string,
      offset?: number,
      limit?: number,
    ): Promise<{ entries: Entry[]; total: number; offset: number }>;
    get(): Promise<Task>;
    cancel(taskId: string): Promise<Task>;
  };
  texts: {
    query(params?: {
      offset?: number;
      limit?: number;
      search?: string;
      status?: "all" | "missing" | "manual";
    }): Promise<{ entries: Entry[]; total: number; offset: number }>;
    locate(id: string): Promise<void>;
  };
  commands: {
    run(commandId: string, inputs?: Record<string, unknown>): Promise<Task>;
  };
  changes: {
    preview(results: Result[]): Promise<Preview>;
    commit(
      previewId: string,
      ids: string[],
      mode?: "fill_missing" | "replace_machine",
    ): Promise<{ written: number }>;
  };
  subscribe(
    callback: (event: { method: string; params: unknown }) => void,
  ): Promise<() => void>;
  followTheme(callback?: (context: Context) => void): Promise<() => void>;
};

export type Host = typeof host;
export function createHost(
  invoke: (
    method: string,
    params?: Record<string, unknown>,
  ) => Promise<unknown>,
  listen: (
    name: string,
    callback: (event: { payload: any }) => void,
  ) => Promise<() => void>,
): Host;
