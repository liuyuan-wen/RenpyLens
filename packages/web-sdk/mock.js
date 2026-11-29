import { createHost } from "./index.js";

/** Explicit development transport; never used as a production IPC fallback. */
export function createMockHost({
  definition,
  entries = [],
  locale = "en_US",
  theme = "light",
  commands = {},
}) {
  const listeners = new Set();
  const context = {

    plugin_id: "preview.plugin",
    locale,
    theme,
    scope: { game_id: "preview", target_lang: "English", generation: 1 },
  };
  let values = Object.fromEntries(
      definition.settings.map((field) => [field.id, field.default ?? ""]),
    ),
    options = {},
    task = { id: "", state: "idle", progress: 0, total: 0, message: "" };
  const previews = new Map();
  const emit = (method, params) =>
    listeners.forEach((callback) => callback({ payload: { method, params } }));
  return createHost(
    async (method, params = {}) => {
      switch (method) {
        case "context.get":
          return context;
        case "ui.describe":
          return definition;
        case "settings.get":
          return { values: { ...values }, options: { ...options } };
        case "settings.patch":
          values = { ...values, ...params.fields };
          options = { ...options, ...params.options };
          emit("settings", {});
          return { values, options };
        case "tasks.get":
          return task;
        case "tasks.start": {
          const id = crypto.randomUUID();
          task = {
            id,
            state: "running",
            progress: 0,
            total: 1,
            message: "",
            command_id: params.command_id,
          };
          const started = { ...task };
          emit("task", started);
          Promise.resolve()
            .then(
              () =>
                commands[params.command_id]?.(params.inputs, entries) ??
                entries,
            )
            .then(
              (result) => {
                if (task.id === id && task.state === "running") {
                  task = { ...task, state: "completed", progress: 1, result };
                  emit("task", task);
                }
              },
              (error) => {
                task = { ...task, state: "failed", error: String(error) };
                emit("task", task);
              },
            );
          return started;
        }
        case "tasks.cancel":
          task = { ...task, state: "cancelled" };
          emit("task", task);
          return task;
        case "tasks.results": {
          const rows = Array.isArray(task.result) ? task.result : [];
          return {
            entries: rows.slice(params.offset, params.offset + params.limit),
            total: rows.length,
            offset: params.offset,
          };
        }
        case "texts.query":
          return {
            entries: entries.slice(
              params.offset ?? 0,
              (params.offset ?? 0) + (params.limit ?? 200),
            ),
            total: entries.length,
            offset: params.offset ?? 0,
          };
        case "texts.locate":
          return;
        case "changes.preview": {
          const preview = {
            id: crypto.randomUUID(),
            scope: context.scope,
            entries: params.results.map((row) => ({ ...row, valid: true })),
          };
          previews.set(preview.id, preview);
          return preview;
        }
        case "changes.commit": {
          const preview = previews.get(params.preview_id);
          if (!preview) throw new Error("Preview expired");
          for (const row of preview.entries) {
            const entry = entries.find((entry) => entry.id === row.id);
            if (entry && params.ids.includes(row.id) && !entry.is_manual)
              entry.translation = row.translation;
          }
          previews.delete(preview.id);
          return { written: params.ids.length };
        }
        case "ui.guard_close":
        case "ui.close":
          return;
        default:
          throw new Error("Mock operation not implemented: " + method);
      }
    },
    async (name, callback) => {
      if (name !== "plugin-event") return () => {};
      listeners.add(callback);
      return () => listeners.delete(callback);
    },
  );
}
