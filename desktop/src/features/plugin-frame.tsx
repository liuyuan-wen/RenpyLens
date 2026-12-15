import React from "react";
import { attachFrame } from "@renpylens/web-sdk/frame";
import { ErrorState, Loading } from "@renpylens/ui";
import { invoke } from "@tauri-apps/api/core";
import { call, native, subscribe } from "../api";

export function PluginFrame({ pluginId, pageId, registerSave, close, context }: {
  pluginId: string;
  pageId: string;
  registerSave: (handler: (() => Promise<boolean>) | null) => void;
  close: () => void;
  context?: import('./plugin-contributions').ContributionContext;
}) {
  const frame = React.useRef<HTMLIFrameElement>(null);
  const actions = React.useRef({ registerSave, close });
  actions.current = { registerSave, close };
  const [grant, setGrant] = React.useState<{ url: string; instance: string }>();
  const [error, setError] = React.useState("");
  React.useEffect(() => {
    let disposed = false;
    let instance: string | undefined;
    void native.window("plugin_page", { plugin_id: pluginId, page_id: pageId, context }).then((value) => {
      instance = value.instance;
      if (disposed) void native.window("plugin_page_close", instance);
      else setGrant(value);
    }).catch((reason) => !disposed && setError(String(reason)));
    return () => {
      disposed = true;
      if (instance) void native.window("plugin_page_close", instance).catch(() => {});
    };
  }, [pluginId, pageId, JSON.stringify(context)]);
  React.useEffect(() => {
    const element = frame.current;
    if (!grant || !element) return;
    const watched = new Set<string>();
    let stopped = false;
    let listening: Promise<unknown>;
    let eventUpdates: Promise<unknown> = Promise.resolve();
    const updateInterest = (action: "subscribe" | "unsubscribe" | "clear", name = "") => {
      const update = eventUpdates.then(async () => {
        if (stopped) throw new Error("Plugin page instance expired");
        await listening;
        if (stopped) throw new Error("Plugin page instance expired");
        const previous = watched.has(name);
        if (action === "clear") {
          if (!watched.size) return;
          watched.clear();
        } else if (action === "subscribe") watched.add(name);
        else watched.delete(name);
        try {
          return await invoke("window_action", {
            action: "plugin_page_event", value: { instance: grant.instance, action, name },
          });
        } catch (error) {
          if (action !== "clear") {
            if (previous) watched.add(name);
            else watched.delete(name);
          }
          throw error;
        }
      });
      eventUpdates = update.catch(() => {});
      return update;
    };
    const clearInterest = () => { void updateInterest("clear").catch(() => {}); };
    element.addEventListener("load", clearInterest);
    const detach = attachFrame(element, {
      invoke: (method, params) => {
        if (method === "events.subscribe" || method === "events.unsubscribe") {
          if (typeof params.name !== "string") return Promise.reject(new Error("Event name missing"));
          return updateInterest(method === "events.subscribe" ? "subscribe" : "unsubscribe", params.name);
        }
        return call("plugins.web_call", {
          plugin_id: pluginId, panel_id: pageId, instance: grant.instance, method, params,
        });
      },
      registerSave: (handler) => actions.current.registerSave(handler),
      close: () => actions.current.close(),
      subscribe: (listener) => {
        let disposed = false;
        let off: (() => void) | undefined;
        listening = subscribe((...[method, payload]) => {
          if (method === 'plugin.task') {
            const task=payload.task;
            if(task.plugin_id===pluginId&&(!task.panel_id||task.panel_id===pageId))listener('plugin-event',{method:'task',params:task});
            return;
          }
          if (method === 'plugins.progress' && payload.instance === grant.instance)
            listener('plugin-service-progress', payload);
          if (method === 'plugins.event' && watched.has(payload.name)) listener('plugin-service-event',payload);
          if (method === "task" && (payload.plugin_id !== pluginId || (payload.panel_id && payload.panel_id !== pageId))) return;
          if (["task", "settings", "texts"].includes(method)) listener("plugin-event", { method, params: method === "settings" ? {} : payload });
          if (["settings", "game", "games"].includes(method)) {
            void call("plugins.web_call", { plugin_id: pluginId, panel_id: pageId, instance: grant.instance,
              method: "context.get", params: {} }).then((context) => !disposed && listener("plugin-context", context)).catch(() => {});
          }
        }).then((value) => { if (disposed) value(); else off = value; });
        return () => { disposed = true; off?.(); };
      },
    });
    return () => {
      stopped = true;
      element.removeEventListener("load", clearInterest);
      detach();
    };
  }, [grant, pluginId, pageId]);
  if (error) return <ErrorState message={error} />;
  if (!grant) return <Loading />;
  return <iframe ref={frame} title={pageId} sandbox="allow-scripts" src={grant.url}
    style={{ width: "100%", height: "100%", border: 0, flex: 1 }} />;
}
