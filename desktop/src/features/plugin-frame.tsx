import React from "react";
import { attachFrame } from "@renpylens/web-sdk/frame";
import { ErrorState, Loading } from "@renpylens/ui";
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
    if (!grant || !frame.current) return;
    const watched = new Set<string>();
    return attachFrame(frame.current, {
      invoke: async (method, params) => {
        const result = await call("plugins.web_call", {
          plugin_id: pluginId, panel_id: pageId, instance: grant.instance, method, params,
        });
        if (method === 'events.subscribe') watched.add(String(params.name));
        return result;
      },
      registerSave: (handler) => actions.current.registerSave(handler),
      close: () => actions.current.close(),
      subscribe: (listener) => {
        let disposed = false;
        let off: (() => void) | undefined;
        void subscribe((...[method, payload]) => {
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
  }, [grant, pluginId, pageId]);
  if (error) return <ErrorState message={error} />;
  if (!grant) return <Loading />;
  return <iframe ref={frame} title={pageId} sandbox="allow-scripts" src={grant.url}
    style={{ width: "100%", height: "100%", border: 0, flex: 1 }} />;
}
