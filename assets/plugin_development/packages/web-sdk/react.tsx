import * as React from "react";
import {
  host as defaultHost,
  type Host,
  type Context,
  type Scope,
  type Definition,
  type Task,
  type SettingsSnapshot,
  type Entry,
  type Preview,
  type Result,
  type PluginField,
  type UiNode,
} from "./index.js";
import {
  UiProvider,
  useUiText,
  Button,
  Input,
  Textarea,
  Switch,
  Select,
  MultiSelect,
  ManagedSelect,
  Password,
  Slider,
  Field,
  Group,
  Collapsible,
  Tabs,
  ErrorState,
  Loading,
  Progress,
  Pagination,
  Checkbox,
} from "@renpylens/ui";
import { messagesFor } from "./messages";
const DataTable = React.lazy(() =>
  import("@renpylens/ui/data").then((module) => ({
    default: module.DataTable,
  })),
);
function sameScope(a: Scope | undefined, b: Scope | undefined) {
  return (
    a?.game_id === b?.game_id &&
    a?.target_lang === b?.target_lang &&
    a?.generation === b?.generation
  );
}
type Flush = () => Promise<boolean>;
type SettingDraft = { fields: Record<string,unknown>; options: Record<string,string[]> };
// Unsaved input only, scoped by the embedding host to one owner/form. No config copy.
const settingDrafts = new Map<string,SettingDraft>();
const Plugin = React.createContext<{
  host: Host;
  context: Context;
  definition: Definition;
  settings: SettingsSnapshot;
  change: (
    fields: Record<string, unknown>,
    options?: Record<string, string[]>,
  ) => void;
  flush: Flush;
  error: string;
  task: Task;
  setTask: React.Dispatch<React.SetStateAction<Task>>;
} | null>(null);
const idle: Task = {
  id: "",
  state: "idle",
  progress: 0,
  total: 0,
  message: "",
};
export function usePlugin() {
  const value = React.useContext(Plugin);
  if (!value) throw new Error("PluginProvider is required");
  return value;
}

export function PluginProvider({
  children,
  host = defaultHost,
  definition: supplied,
  registerSave,
  draftKey,
}: {
  children: React.ReactNode;
  host?: Host;
  definition?: Definition;
  registerSave?: (flush: Flush | null) => void;
  draftKey?: string;
}) {
  const [draft] = React.useState<SettingDraft>(()=>{
    const saved=draftKey ? settingDrafts.get(draftKey) : undefined;
    const next={fields:{...saved?.fields},options:{...saved?.options}};
    if (draftKey) settingDrafts.set(draftKey,next);
    return next;
  });
  const mounted=React.useRef(true);
  React.useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  const [context, setContext] = React.useState<Context>(),
    [loadedDefinition, setDefinition] = React.useState(supplied),
    [settings, setSettings] = React.useState<SettingsSnapshot>({
      values: {},
      options: {},
    }),
    [error, setError] = React.useState(""),
    [task, setTask] = React.useState<Task>(idle);
  const pending = React.useRef(draft.fields),
    optionDrafts = React.useRef(draft.options),
    timer = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined),
    writing = React.useRef<Promise<boolean> | null>(null);
  const definition = supplied ?? loadedDefinition;
  const contextRef = React.useRef<Context | undefined>(undefined);
  const refreshSettings = React.useCallback(async () => {
    const saved = await host.settings.get();
    if (!mounted.current) return;
    setSettings({
      values: { ...saved.values, ...pending.current },
      options: { ...saved.options, ...optionDrafts.current },
    });
  }, [host]);
  const flush = React.useCallback((): Promise<boolean> => {
    clearTimeout(timer.current);
    if (!mounted.current) return Promise.resolve(false);
    if (writing.current) return writing.current;
    const drain = async () => {
      while (
        Object.keys(pending.current).length ||
        Object.keys(optionDrafts.current).length
      ) {
        const fields = { ...pending.current },
          options = { ...optionDrafts.current };
        try {
          const saved = await host.settings.patch(fields, options);
          if (!mounted.current) return false;
          for (const [key, value] of Object.entries(fields))
            if (pending.current[key] === value) delete pending.current[key];
          for (const [key, value] of Object.entries(options))
            if (optionDrafts.current[key] === value)
              delete optionDrafts.current[key];
          setSettings({
            values: { ...saved.values, ...pending.current },
            options: { ...saved.options, ...optionDrafts.current },
          });
          setError("");
        } catch (error) {
          if (mounted.current) setError(String(error));
          return false;
        }
      }
      return true;
    };
    writing.current = drain().finally(() => {
      writing.current = null;
    });
    return writing.current;
  }, [host]);
  const change = React.useCallback(
    (
      fields: Record<string, unknown>,
      options: Record<string, string[]> = {},
    ) => {
      Object.assign(pending.current, fields);
      Object.assign(optionDrafts.current, options);
      setSettings((current) => ({
        values: { ...current.values, ...fields },
        options: { ...current.options, ...options },
      }));
      clearTimeout(timer.current);
      timer.current = setTimeout(() => void flush(), 600);
    },
    [flush],
  );
  React.useEffect(() => {
    registerSave?.(flush);
    return () => {
      registerSave?.(null);
      clearTimeout(timer.current);
    };
  }, [registerSave, flush]);
  React.useEffect(() => {
    if (!context || registerSave) return;
    let disposed = false,
      closing = false,
      off: (() => void) | undefined,
      offPrepare: (() => void) | undefined;
    void host.onPrepare(flush).then(unsubscribe => {
      if (disposed) unsubscribe(); else offPrepare=unsubscribe;
    }).catch(e => setError(String(e)));
    void host
      .onClose(async () => {
        if (closing) return;
        closing = true;
        try {
          const saved = await flush();
          if (saved) await host.close();
          return saved;
        } catch (e) {
          setError(String(e));
          return false;
        } finally {
          closing = false;
        }
      })
      .then(async (unsubscribe) => {
        if (disposed) {
          unsubscribe();
          return;
        }
        off = unsubscribe;
        await host.guardClose(true);
      })
      .catch((e) => setError(String(e)));
    return () => {
      disposed = true;
      off?.();
      offPrepare?.();
      void host.guardClose(false).catch(() => {});
    };
  }, [host, Boolean(context), registerSave, flush]);
  React.useEffect(() => {
    let disposed = false;
    const cleanups: Array<() => void> = [];
    const listen = (off: () => void) => {
      if (disposed) off();
      else cleanups.push(off);
    };
    void (async () => {
      const definition = supplied ?? (await host.describe());
      if (disposed) return;
      setDefinition(definition);
      const capabilities = definition.panel.capabilities;
      if (capabilities.includes("settings.read")) await refreshSettings();
      if (capabilities.includes("commands.run")) {
        const task = await host.tasks.get();
        if (!disposed) setTask(task);
      }
      listen(
        await host.followTheme((context) => {
          if (!disposed) {
            contextRef.current = context;
            setContext(context);
          }
        }),
      );
      listen(
        await host.subscribe((event) => {
          if (disposed) return;
          if (event.method === "task") {
            const next = event.params as Task;
            if (!next.scope || sameScope(next.scope, contextRef.current?.scope))
              setTask(next);
          }
          if (
            event.method === "settings" &&
            capabilities.includes("settings.read")
          )
            void refreshSettings().catch((e) => setError(String(e)));
        }),
      );
    })().catch((error) => {
      if (!disposed) setError(String(error));
    });
    return () => {
      disposed = true;
      cleanups.forEach((off) => off());
    };
  }, [host, refreshSettings]);
  React.useEffect(() => {
    if (context)
      setTask((current) =>
        current.scope && !sameScope(current.scope, context.scope)
          ? idle
          : current,
      );
  }, [
    context?.scope.game_id,
    context?.scope.target_lang,
    context?.scope.generation,
  ]);
  const messages = messagesFor(context?.locale ?? "en_US");
  return (
    <UiProvider locale={context?.locale} text={(key) => messages[key] ?? key}>
      {error && <ErrorState message={error} retry={() => void flush()} />}
      {!context || !definition ? (
        !error && <Loading />
      ) : (
        <Plugin.Provider
          value={{
            host,
            context,
            definition,
            settings,
            change,
            flush,
            error,
            task,
            setTask,
          }}
        >
          {children}
        </Plugin.Provider>
      )}
    </UiProvider>
  );
}
export function usePluginSettings() {
  const { settings, change, flush, error } = usePlugin();
  return { ...settings, change, flush, error };
}
export function useCommand() {
  const { host, context, flush, task, setTask } = usePlugin();
  const scope = React.useRef(context.scope);
  scope.current = context.scope;
  return {
    task,
    run: async (id: string, inputs?: Record<string, unknown>) => {
      if (!(await flush())) return false;
      const started = await host.commands.run(id, inputs);
      if (started.scope && !sameScope(started.scope, scope.current))
        return false;
      setTask((current) =>
        current.id === started.id && current.state !== "idle"
          ? current
          : started,
      );
      return true;
    },
    cancel: async () => setTask(await host.tasks.cancel(task.id)),
  };
}
export function useTexts(offset = 0, search = "") {
  const { host, context } = usePlugin();
  const [page, setPage] = React.useState<{ entries: Entry[]; total: number }>({
      entries: [],
      total: 0,
    }),
    [error, setError] = React.useState("");
  const [revision, invalidate] = React.useReducer((n: number) => n + 1, 0);
  const scope = JSON.stringify(context.scope);
  React.useEffect(() => {
    let disposed = false;
    let off: (() => void) | undefined;
    void host
      .subscribe((event) => {
        if (
          !disposed &&
          event.method === "texts" &&
          JSON.stringify(event.params) === scope
        )
          invalidate();
      })
      .then((unsubscribe) => {
        if (disposed) unsubscribe();
        else off = unsubscribe;
      });
    return () => {
      disposed = true;
      off?.();
    };
  }, [host, scope]);
  React.useEffect(() => {
    let current = true;
    setPage({ entries: [], total: 0 });
    void host.texts.query({ offset, limit: 200, search }).then(
      (value) => {
        if (current) {
          setPage(value);
          setError("");
        }
      },
      (error) => {
        if (current) setError(String(error));
      },
    );
    return () => {
      current = false;
    };
  }, [host, scope, offset, search, revision]);
  return { ...page, error };
}
export function useChanges() {
  const { host, context } = usePlugin();
  const [preview, setPreview] = React.useState<Preview>();
  const [busy, setBusy] = React.useState(false);
  const working = React.useRef(false);
  const scope = JSON.stringify(context.scope),
    current = React.useRef(scope);
  current.current = scope;
  React.useEffect(() => setPreview(undefined), [scope]);
  return {
    preview,
    busy,
    prepare: async (results: Result[]) => {
      if (working.current) return;
      working.current = true;
      setBusy(true);
      try {
        const expected = current.current,
          result = await host.changes.preview(results);
        if (current.current === expected) setPreview(result);
      } finally {
        working.current = false;
        setBusy(false);
      }
    },
    commit: async (ids: string[]) => {
      if (!preview || working.current) return;
      working.current = true;
      setBusy(true);
      try {
        await host.changes.commit(preview.id, ids);
        setPreview(undefined);
      } finally {
        working.current = false;
        setBusy(false);
      }
    },
  };
}
export function SettingControl({
  field,
  value,
  onChange,
  options = [],
  onOptionsChange,
  disabled,
}: {
  field: PluginField;
  value: unknown;
  onChange: (value: unknown) => void;
  options?: string[];
  onOptionsChange?: (values: string[], value: string) => void;
  disabled?: boolean;
}) {
  const t = useUiText(),
    label = field.label ?? field.name ?? field.id;
  const presets = (field.options ?? []).map((option) =>
    typeof option === "string" ? { label: option, value: option } : option,
  );
  if (field.type === "boolean")
    return (
      <Switch
        label={label}
        checked={Boolean(value)}
        onChange={onChange}
        disabled={disabled}
      />
    );
  if (field.type === "choice")
    return (
      <Select
        label={label}
        value={String(value ?? "")}
        options={presets}
        onChange={onChange}
        disabled={disabled}
      />
    );
  if (field.type === "multiselect")
    return (
      <MultiSelect
        label={label}
        value={Array.isArray(value) ? value : []}
        options={presets}
        onChange={onChange}
        disabled={disabled}
      />
    );
  if (field.type === "password")
    return (
      <Password
        label={label}
        value={String(value ?? "")}
        onChange={onChange}
        disabled={disabled}
      />
    );
  if (field.type === "textarea")
    return (
      <Textarea
        aria-label={label}
        value={String(value ?? "")}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
      />
    );
  if (field.type === "slider")
    return (
      <Slider
        label={label}
        value={Number(value ?? 0)}
        min={field.min}
        max={field.max}
        step={field.step}
        onChange={onChange}
        disabled={disabled}
      />
    );
  if (field.type === "managed_choice")
    return (
      <ManagedSelect
        label={label}
        value={String(value ?? "")}
        disabled={disabled}
        options={[
          ...presets.map((option) => ({ ...option, removable: false })),
          ...options
            .filter((value) => !presets.some((p) => p.value === value))
            .map((value) => ({ value, removable: true })),
        ]}
        onSelect={async (value) => {
          onChange(value);
          return true;
        }}
        onAdd={async (value) => {
          onOptionsChange?.([...options, value], value);
          return true;
        }}
        onRemove={async (removed) => {
          const remaining = options.filter((value) => value !== removed);
          onOptionsChange?.(
            remaining,
            value === removed
              ? (presets[0]?.value ?? remaining[0] ?? "")
              : String(value),
          );
          return true;
        }}
        messages={{
          add: t("sdk.add"),
          remove: t("sdk.remove"),
          value: label,
          exists: t("sdk.exists"),
          choose: t("sdk.choose"),
          title: t("sdk.add"),
          cancel: t("common.cancel"),
        }}
      />
    );
  return (
    <Input
      aria-label={label}
      type={["integer", "number"].includes(field.type) ? "number" : "text"}
      value={String(value ?? "")}
      min={field.min}
      max={field.max}
      step={field.type === "integer" ? 1 : (field.step ?? "any")}
      disabled={disabled}
      onChange={(event) =>
        onChange(
          ["integer", "number"].includes(field.type) &&
            event.target.value !== ""
            ? Number(event.target.value)
            : event.target.value,
        )
      }
    />
  );
}
export function SettingsForm() {
  const { definition, settings, change } = usePlugin();
  return (
    <>
      {definition.settings.map((field) => (
        <Field key={field.id} label={field.label ?? field.id} hint={field.hint}>
          <SettingControl
            field={field}
            value={settings.values[field.id] ?? field.default}
            options={settings.options[field.id]}
            onChange={(value) => change({ [field.id]: value })}
            onOptionsChange={(options, value) =>
              change({ [field.id]: value }, { [field.id]: options })
            }
            disabled={!definition.panel.capabilities.includes("settings.write")}
          />
        </Field>
      ))}
    </>
  );
}
function TextTable({ rows }: { rows: Entry[] }) {
  const { host, definition } = usePlugin(),
    t = useUiText(),
    [error, setError] = React.useState("");
  return (
    <>
      <React.Suspense fallback={<Loading />}>
        <DataTable
          rows={rows}
          rowKey={(row) => (row as Entry).id}
          columns={[
            {
              id: "source",
              label: t("sdk.source"),
              render: (row) => (row as Entry).source,
            },
            {
              id: "translation",
              label: t("sdk.translation"),
              render: (row) => (row as Entry).translation,
            },
            ...(definition.panel.capabilities.includes("texts.read")
              ? [
                  {
                    id: "locate",
                    label: "",
                    render: (row: unknown) => (
                      <Button
                        onClick={() =>
                          void host.texts
                            .locate((row as Entry).id)
                            .catch((e) => setError(String(e)))
                        }
                      >
                        {t("sdk.locate")}
                      </Button>
                    ),
                  },
                ]
              : []),
          ]}
        />
      </React.Suspense>
      {error && <ErrorState message={error} />}
    </>
  );
}
function TextResults() {
  const [offset, setOffset] = React.useState(0),
    queried = useTexts(offset);
  return (
    <>
      <TextTable rows={queried.entries} />
      <Pagination
        offset={offset}
        limit={200}
        total={queried.total}
        onChange={setOffset}
      />
      {queried.error && <ErrorState message={queried.error} />}
    </>
  );
}
function CommandResults() {
  const { host, task } = usePlugin(),
    [offset, setOffset] = React.useState(0),
    [rows, setRows] = React.useState<Entry[]>([]),
    [total, setTotal] = React.useState(0),
    [error, setError] = React.useState("");
  React.useEffect(() => {
    let active = true;
    void host.tasks.results(task.id, offset).then(
      (page) => {
        if (active) {
          setRows(page.entries);
          setTotal(page.total);
        }
      },
      (e) => {
        if (active) setError(String(e));
      },
    );
    return () => {
      active = false;
    };
  }, [host, task.id, offset]);
  return (
    <>
      {error && <ErrorState message={error} />}
      <TextTable rows={rows} />
      <Pagination
        offset={offset}
        limit={200}
        total={total}
        onChange={setOffset}
      />
    </>
  );
}
function PagedPreview() {
  const { host, task } = usePlugin(),
    [offset, setOffset] = React.useState(0),
    [page, setPage] = React.useState<{ entries: Result[]; total: number }>({
      entries: [],
      total: 0,
    }),
    [error, setError] = React.useState("");
  React.useEffect(() => {
    let active = true;
    void host.tasks.results(task.id, offset).then(
      (page) => {
        if (active) setPage(page);
      },
      (e) => {
        if (active) setError(String(e));
      },
    );
    return () => {
      active = false;
    };
  }, [host, task.id, offset]);
  return (
    <>
      {error && <ErrorState message={error} />}
      <ChangePreview key={offset} results={page.entries} />
      <Pagination
        offset={offset}
        limit={200}
        total={page.total}
        onChange={setOffset}
      />
    </>
  );
}
function ChangePreview({ results }: { results: Result[] }) {
  const { definition } = usePlugin(),
    { preview, busy, prepare, commit } = useChanges(),
    [error, setError] = React.useState(""),
    [selected, setSelected] = React.useState<string[]>([]),
    t = useUiText();
  return (
    <div className="rl-stack">
      <Button
        disabled={busy}
        onClick={() => {
          setSelected([]);
          void prepare(results).catch((e) => setError(String(e)));
        }}
      >
        {t("sdk.preview")}
      </Button>
      {preview && (
        <>
          <div className="rl-virtual">
            {preview.entries.map((entry) => (
              <label key={entry.id} className="rl-row">
                <Checkbox
                  aria-label={entry.source}
                  disabled={!entry.valid}
                  checked={selected.includes(entry.id)}
                  onChange={(e) =>
                    setSelected(
                      e.target.checked
                        ? [...selected, entry.id]
                        : selected.filter((id) => id !== entry.id),
                    )
                  }
                />
                <span>{entry.source}</span>
                <span>{entry.translation}</span>
              </label>
            ))}
          </div>
          <Button
            disabled={
              busy ||
              !selected.length ||
              !definition.panel.capabilities.includes("changes.write")
            }
            onClick={() =>
              void commit(selected).catch((e) => setError(String(e)))
            }
          >
            {t("sdk.apply")}
          </Button>
        </>
      )}
      {error && <ErrorState message={error} />}
    </div>
  );
}
export function DeclarativePanel() {
  const { definition, settings, change, task } = usePlugin(),
    command = useCommand(),
    t = useUiText();
  const [inputs, setInputs] = React.useState<
      Record<string, Record<string, unknown>>
    >({}),
    [error, setError] = React.useState("");
  const run = (action: () => Promise<unknown>) => {
    setError("");
    void action().catch((e) => setError(String(e)));
  };
  const inputValues = (id: string) => ({
    ...Object.fromEntries(
      (
        definition.commands.find((command) => command.id === id)?.inputs ?? []
      ).map((field) => [field.id, field.default]),
    ),
    ...inputs[id],
  });
  const matches = (condition: NonNullable<UiNode["visibleWhen"]>) =>
    JSON.stringify(
      (condition.source === "inputs"
        ? inputValues(condition.command ?? definition.panel.command ?? "")
        : settings.values)?.[condition.field],
    ) === JSON.stringify(condition.equals);
  const render = (nodes: UiNode[], parentDisabled = false): React.ReactNode =>
    nodes.map((node, index) => {
      if (node.visibleWhen && !matches(node.visibleWhen)) return null;
      const key = node.id ?? `${node.type}-${index}`,
        label = node.label ?? "",
        disabled =
          parentDisabled ||
          (node.disabledWhen ? matches(node.disabledWhen) : false),
        children = render(node.children ?? [], disabled),
        id = node.command ?? definition.panel.command ?? "";
      const active = task.state === "running" || task.state === "cancelling";
      switch (node.type) {
        case "group":
          return (
            <Group key={key} title={label}>
              {children}
            </Group>
          );
        case "row":
        case "column":
          return (
            <div
              key={key}
              className={node.type === "row" ? "rl-row" : "rl-stack"}
            >
              {children}
            </div>
          );
        case "collapse":
          return (
            <Collapsible key={key} title={label}>
              {children}
            </Collapsible>
          );
        case "tabs":
          return (
            <Tabs
              key={key}
              label={label}
              tabs={(node.children ?? [])
                .filter((tab) => !tab.visibleWhen || matches(tab.visibleWhen))
                .map((tab, i) => ({
                  id: tab.id ?? String(i),
                  label: tab.label ?? "",
                  content: render(
                    tab.children ?? [],
                    disabled ||
                      Boolean(tab.disabledWhen && matches(tab.disabledWhen)),
                  ),
                }))}
            />
          );
        case "field": {
          const persistent = node.source !== "inputs",
            field = (
              persistent
                ? definition.settings
                : (definition.commands.find((command) => command.id === id)
                    ?.inputs ?? [])
            ).find((field) => field.id === node.field);
          if (!field) return null;
          const optionKey = persistent ? field.id : `${id}:${field.id}`;
          const value =
            (persistent ? settings.values : inputValues(id))?.[field.id] ??
            field.default ??
            (field.type === "multiselect"
              ? []
              : field.type === "boolean"
                ? false
                : "");
          return (
            <Field
              key={key}
              label={label || field.label || field.id}
              hint={field.hint}
            >
              <SettingControl
                field={field}
                value={value}
                options={settings.options[optionKey]}
                disabled={
                  disabled ||
                  (persistent &&
                    !definition.panel.capabilities.includes("settings.write"))
                }
                onChange={(value) =>
                  persistent
                    ? change({ [field.id]: value })
                    : setInputs((old) => ({
                        ...old,
                        [id]: { ...old[id], [field.id]: value },
                      }))
                }
                onOptionsChange={(options, value) => {
                  if (persistent)
                    change({ [field.id]: value }, { [optionKey]: options });
                  else {
                    change({}, { [optionKey]: options });
                    setInputs((old) => ({
                      ...old,
                      [id]: { ...old[id], [field.id]: value },
                    }));
                  }
                }}
              />
            </Field>
          );
        }
        case "command":
          return (
            <Button
              key={key}
              disabled={disabled || active}
              onClick={() => run(() => command.run(id, inputs[id]))}
            >
              {label ||
                definition.commands.find((command) => command.id === id)
                  ?.name ||
                id}
            </Button>
          );
        case "cancel":
          return (
            <Button
              key={key}
              disabled={disabled || !active}
              onClick={() => run(command.cancel)}
            >
              {label || t("common.cancel")}
            </Button>
          );
        case "progress":
          return (
            <Progress
              key={key}
              value={task.progress}
              total={task.total}
              label={task.message || t(`sdk.${task.state}`)}
            />
          );
        case "texts":
          return <TextResults key={key} />;
        case "results":
          return task.state === "completed" ? (
            Array.isArray(task.result) ||
            (task.result as { kind?: string })?.kind === "paged" ? (
              <CommandResults key={task.id} />
            ) : (
              <pre key={key}>{JSON.stringify(task.result, null, 2)}</pre>
            )
          ) : null;
        case "preview":
          return task.state === "completed" ? (
            <PagedPreview key={task.id} />
          ) : null;
        case "summary":
          return <p key={key}>{label || task.message}</p>;
      }
    });
  return (
    <div className="rl-stack">
      {render(definition.panel.content ?? [])}
      {task.error && <ErrorState message={task.error} />}
      {error && <ErrorState message={error} />}
    </div>
  );
}
