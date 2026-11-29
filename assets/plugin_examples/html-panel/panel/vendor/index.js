/** RenpyLens Web SDK for isolated embedded pages and plugin windows. */
import { frameTransport } from "./frame.js";
import { ServiceError } from "./errors.js";
export { ServiceError } from "./errors.js";
const embedded = typeof window !== "undefined" && window.parent !== window ? frameTransport() : null;
const invoke = (method, params = {}) => {
  if (embedded) return embedded.invoke(method, params);
  if (!window.__TAURI__?.core)
    return Promise.reject(new Error("Open this panel in RenpyLens"));
  return window.__TAURI__.core.invoke("plugin_call", { method, params });
};
export function createHost(invoke, listen) {
  const transport = invoke;
  invoke = async (method, params) => {
    try { return await transport(method, params); }
    catch (error) { throw error instanceof ServiceError ? error : new ServiceError(error); }
  };
  async function serviceCall(service, method, params, {provider, signal, onProgress} = {}) {
    const cancelled = () => new ServiceError({code:'CANCELLED', message:'Service request cancelled', details:null});
    if (signal?.aborted) throw cancelled();
    const {request_id} = await invoke('services.open', {});
    let off, timer, rejectCall;
    const interrupted = new Promise((_, reject) => { rejectCall = reject; });
    const cancel = (error = cancelled()) => {
      rejectCall(error);
      void invoke('services.cancel', {request_id}).catch(() => {});
    };
    const abort = () => cancel();
    try {
      off = await listen('plugin-service-progress', ({payload}) => {
        if (payload.request_id !== request_id) return;
        try { onProgress?.(payload.value); } catch (error) { cancel(error); }
      });
      signal?.addEventListener('abort', abort, {once:true});
      if (signal?.aborted) throw cancelled();
      timer = setTimeout(() => cancel(new ServiceError({code:'TIMEOUT', message:'Service request timed out', details:null})), 120000);
      return await Promise.race([invoke('services.call', {service, method, params, provider, request_id}), interrupted]);
    } finally {
      clearTimeout(timer); off?.(); signal?.removeEventListener('abort', abort);
      void invoke('services.cancel', {request_id}).catch(() => {});
    }
  }
  return {
    onClose: (callback) => listen("plugin-close-requested", callback),
    onPrepare: (callback) => listen("plugin-save-requested", async ({payload}) => {
      let saved = false;
      try { saved = (await callback()) !== false; }
      finally { await invoke('ui.save_result', {request_id:payload.request_id, saved}); }
    }),
    guardClose: (enabled) => invoke("ui.guard_close", { enabled }),
    close: () => invoke("ui.close"),
    context: () => invoke("context.get"),
    describe: () => invoke("ui.describe"),
    settings: {
      get: () => invoke("settings.get"),
      patch: (fields, options = {}) =>
        invoke("settings.patch", { fields, options }),
    },
    tasks: {
      results: (taskId, offset = 0, limit = 200) =>
        invoke("tasks.results", { task_id: taskId, offset, limit }),
      get: () => invoke("tasks.get"),
      cancel: (taskId) => invoke("tasks.cancel", { task_id: taskId }),
    },
    texts: {
      query: (params) => invoke("texts.query", params),
      locate: (id) => invoke("texts.locate", { id }),
    },
    commands: {
      run: (commandId, inputs = {}) =>
        invoke("tasks.start", { command_id: commandId, inputs }),
    },
    changes: {
      preview: (results) => invoke("changes.preview", { results }),
      commit: (previewId, ids, mode = "fill_missing") =>
        invoke("changes.commit", { preview_id: previewId, ids, mode }),
    },
    services: {
      require: (service) => ({ call: (method, params, options) => serviceCall(service, method, params, options) }),
    },
    events: {
      async subscribe(name, callback) {
        await invoke('events.subscribe', {name});
        return listen('plugin-service-event', ({payload}) => {
          if (payload.name === name) callback(payload.payload);
        });
      },
    },
    async subscribe(callback) {
      return listen("plugin-event", (event) => callback(event.payload));
    },
    async followTheme(callback = () => {}) {
      const apply = (context) => {
        const media = matchMedia("(prefers-color-scheme: dark)");
        document.documentElement.dataset.theme =
          context.theme === "system"
            ? media.matches
              ? "dark"
              : "light"
            : context.theme;
        document.documentElement.lang = context.locale.replace("_", "-");
        callback(context);
      };
      let context = await invoke("context.get");
      apply(context);
      const media = matchMedia("(prefers-color-scheme: dark)"),
        onMedia = () => apply(context);
      media.addEventListener("change", onMedia);
      const off = await listen("plugin-context", (event) => {
        context = { ...context, ...event.payload };
        apply(context);
      });
      return () => {
        off();
        media.removeEventListener("change", onMedia);
      };
    },
  };
}
export const host = createHost(invoke, (name, callback) =>
  embedded ? embedded.listen(name, callback) : window.__TAURI__.event.listen(name, callback),
);
