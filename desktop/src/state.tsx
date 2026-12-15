import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { matchQuery, useQuery, useQueryClient, type QueryClient, type QueryFilters } from "@tanstack/react-query";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { call, subscribe } from "./api";
import type {
  InitialState,
  Settings,
  Task,
  NativeShortcutIssues,
} from "./domain";
import type { Log } from "./domain";
import { mergeLogs } from "./logs";
import { updateWorkFavorite } from "./libraryFavorites";
import { updateVersionLabel } from "./features/library/versionLabels";
import type { CommandResults, DesktopEvent, EventPayloads } from "../../packages/protocol";
import fallbackMessages from "../../assets/locales/en_US.json";

export const applicationKey = ["application"];
export const dailyQuotaKey = ["daily-quota"];
export function useDailyQuota() {
  return useQuery({queryKey:dailyQuotaKey,queryFn:()=>call("translation.daily_quota.status"),
    retry:false,staleTime:0,refetchOnWindowFocus:true});
}
export type UpdateStatus = CommandResults["updates.status"];
export const updateStatusKey = ["desktop-update-status"];
export const updateOfferKey = ["desktop-update-offer"];
export function mergeUpdateStatus(query: QueryClient, status: UpdateStatus) {
  query.setQueryData<UpdateStatus>(updateStatusKey, old =>
    old && old.seq > status.seq ? old : { ...status, last_result: status.last_result ?? old?.last_result });
}
export function useUpdateStatus() {
  const query = useQueryClient();
  return useQuery({ queryKey: updateStatusKey, staleTime: 0, retry: false,
    queryFn: async () => {
      const status = await call("updates.status");
      const old = query.getQueryData<UpdateStatus>(updateStatusKey);
      return old && old.seq > status.seq ? old : { ...status, last_result: status.last_result ?? old?.last_result };
    } });
}
const closingKey = ["application-closing"];
const settingsRevisionKey = ["application-settings-revision"];
const logStreamKey = ["logs"];
let logWatchRequest = Promise.resolve<unknown>(undefined);

function watchNativeLogs(active: boolean) {
  // Finish the previous update before sending the next one, including effect remounts.
  logWatchRequest = logWatchRequest.catch(() => {}).then(() => invoke("core_call", {
    method: "logs.watch", params: { window: getCurrentWindow().label, active },
  }));
  return logWatchRequest;
}

type ApplicationRead = "plugins.runtime" | "translation.providers";
type LocaleUpdate = CommandResults["locale.get"] & { status?: string };
type CoreEvent = DesktopEvent | ["closing", { active?: boolean }] | ["locale", LocaleUpdate];

function mergeSettings(query: QueryClient, fields: Record<string, unknown>, revision: number, complete = false) {
  if (revision < (query.getQueryData<number>(settingsRevisionKey) ?? 0)) return;
  query.setQueryData(settingsRevisionKey, revision);
  query.setQueryData<InitialState>(applicationKey, (old) => old && ({
    ...old,
    settings: complete ? fields as Settings : { ...old.settings, ...fields },
    scope: typeof fields.target_lang === "string" && old.scope
      ? { ...old.scope, target_lang: fields.target_lang }
      : old.scope,
  }));
}

export function useApplication() {
  const query = useQueryClient();
  return useQuery({
    queryKey: applicationKey,
    enabled: !query.getQueryData(closingKey),
    queryFn: () => {
      if (query.getQueryData(closingKey)) {
        const state = query.getQueryData<InitialState>(applicationKey);
        if (state) return state;
        throw new Error("Core is closing");
      }
      return call("state.get");
    },
    staleTime: Infinity,
    retry: false,
  });
}
export function useCoreEvents(
  onDisconnect: () => void,
  onError: (message: string) => void,
  onKeyExpired?: () => void,
) {
  const query = useQueryClient();
  useEffect(() => {
    let disposed = false;
    let off: (() => void) | undefined;
    let offFocus: (() => void) | undefined;
    let watchingFocus = false;
    let nativeFocused: boolean | undefined;
    const cache = query.getQueryCache();
    let logActive = false;
    let logEpoch = 0;
    // React Query may structurally share the result. Keep the indexed snapshot
    // with the stream so its identity survives observer notifications.
    let logRows: Log[] = [];
    const updateLogInterest = () => {
      const hasViewer = Boolean(off && !disposed &&
        cache.find({ queryKey: logStreamKey, exact: true })?.getObserversCount());
      if (hasViewer && !watchingFocus && isTauri()) {
        watchingFocus = true;
        void Promise.resolve().then(() => getCurrentWindow().onFocusChanged(({ payload }) => {
          nativeFocused = payload;
          updateLogInterest();
        })).then((unlisten) => {
          if (disposed) unlisten();
          else offFocus = unlisten;
        }).catch(() => {});
      }
      const active = hasViewer && !query.getQueryData(closingKey) &&
        document.visibilityState === "visible" && (nativeFocused ?? document.hasFocus());
      if (logActive === active) return;
      logActive = active;
      const epoch = ++logEpoch;
      if (!active && logRows.length) {
        logRows = [];
        query.setQueryData(logStreamKey, logRows);
      }
      if (!isTauri()) return;
      void watchNativeLogs(active).then(async () => {
        if (!active || epoch !== logEpoch) return;
        const currentPage: QueryFilters = {
          queryKey: ["log-page"],
          predicate: ({ queryKey }) => !queryKey[1] && !queryKey[2],
        };
        // The initial page may have been sampled just before the host saw the
        // subscription. Start a fresh read after interest is acknowledged.
        await query.cancelQueries(currentPage);
        if (epoch === logEpoch) await query.invalidateQueries(currentPage);
      }).catch(() => {});
    };
    const unwatchCache = cache.subscribe(({ type, query }) => {
      if ((type === "observerAdded" || type === "observerRemoved") &&
          query.queryKey.length === 1 && query.queryKey[0] === logStreamKey[0])
        updateLogInterest();
    });
    document.addEventListener("visibilitychange", updateLogInterest);
    window.addEventListener("focus", updateLogInterest);
    window.addEventListener("blur", updateLogInterest);
    let timer: ReturnType<typeof setTimeout> | undefined;
    let pending: QueryFilters[] = [];
    let selectionRunning: boolean | undefined;
    const refresh = new Map<ApplicationRead, AbortController>();
    const queued = new Set<ApplicationRead>();
    const cancelPending = () => {
      clearTimeout(timer);
      timer = undefined;
      pending = [];
      queued.clear();
      for (const controller of refresh.values()) controller.abort();
      refresh.clear();
    };
    const schedule = () => {
      if (timer) return;
      timer = setTimeout(() => {
        timer = undefined;
        if (query.getQueryData(closingKey)) return;
        const filters = pending;
        pending = [];
        if (filters.length)
          void query.invalidateQueries({ predicate: (entry) => filters.some((filter) => matchQuery(filter, entry)) });
        for (const method of queued) {
          const controller = new AbortController();
          refresh.set(method, controller);
          const options = { signal: controller.signal };
          const read = method === "plugins.runtime"
            ? call(method, {}, options).then((runtime) => ({ runtime }))
            : call(method, {}, options).then((providers) => ({ providers }));
          void read.then((fields) => {
            if (controller.signal.aborted) return;
            if ("runtime" in fields) query.setQueryData(["plugin-runtime"], fields.runtime);
            query.setQueryData<InitialState>(applicationKey, (old) => old && { ...old, ...fields });
          }).catch(() => {}).finally(() => {
            if (refresh.get(method) === controller) refresh.delete(method);
          });
        }
        queued.clear();
      }, 60);
    };
    const invalidate = (filters: QueryFilters) => {
      pending.push(filters);
      schedule();
    };
    const refreshField = (method: ApplicationRead) => {
      refresh.get(method)?.abort();
      queued.add(method);
      schedule();
    };
    subscribe((...[method, params]: CoreEvent) => {
      if (method === "daily_quota") { query.setQueryData(dailyQuotaKey,params); return; }
      if (method === "open_translation_services") { window.dispatchEvent(new Event("open-translation-services")); return; }
      if (method === "updates.progress") { mergeUpdateStatus(query, params); return; }
      if (method === "updates.result") {
        query.setQueryData<UpdateStatus>(updateStatusKey, old =>
          old?.last_result && old.last_result.seq >= params.seq ? old : ({
          ...(old ?? {seq: 0, phase: "idle", received_bytes: 0, total_bytes: 0}), last_result: params }));
        return;
      }
      if (method === "closing") {
        const active = params?.active ?? true;
        query.setQueryData(closingKey, active);
        updateLogInterest();
        if (active) {
          cancelPending();
          void query.cancelQueries({ predicate: ({ queryKey: [key] }) =>
            key === "application" || key === "plugins" || key === "plugin-runtime" },
          { revert: false, silent: true });
        }
        return;
      }
      if (method === "disconnected") {
        cancelPending();
        onDisconnect();
        return;
      }
      if (query.getQueryData(closingKey)) return;
      if (method === "log" || method === "log_batch") {
        if (logActive) {
          const next = mergeLogs(logRows, method === "log" ? [params] : params);
          if (next !== logRows) {
            logRows = next;
            query.setQueryData(logStreamKey, logRows);
          }
        }
        return;
      }
      if (method === "error") {
        if (params.code === "KEY_EXPIRED" && onKeyExpired) {
          onKeyExpired();
          return;
        }
        onError(params.message);
        return;
      }
      if (method === "ready") {
        void query.cancelQueries({ queryKey: applicationKey, exact: true });
        query.setQueryData(applicationKey, params);
        return;
      }
      if (method === "locale") {
        const { locale, messages, status } = params;
        query.setQueryData<InitialState>(applicationKey, (old) => old && ({
          ...old, locale, messages, status: status ?? old.status,
        }));
        return;
      }
      if (method === "shortcut_status") {
        query.setQueryData(["shortcut-status"], params as NativeShortcutIssues);
        return;
      }
      if (method === "ocr") {
        query.setQueryData(["ocr-status"], params);
        return;
      }
      if (method === "settings") {
        const { fields, revision, changed_plugins } = params;
        mergeSettings(query, fields, revision);
        if ("plugins" in fields || "ui_language" in fields || changed_plugins?.length) {
          invalidate({ queryKey: ["plugins"] });
          refreshField("plugins.runtime");
          refreshField("translation.providers");
        } else if ("custom_openai_channels" in fields) {
          refreshField("translation.providers");
        }
        if ("plugin_pending_bindings" in fields || "plugin_service_bindings" in fields)
          refreshField("plugins.runtime");
      }
      if (method === "fonts" || method === "settings" &&
          ["target_lang", "ui_language", "font_adaptation", "overlay", "plugins"].some((field) => field in params.fields)) {
        for (const key of ["font-catalog", "font-downloads", "font-preview", "font-check", "font-picker-preview", "game-fonts", "game-font-preview"])
          invalidate({ queryKey: [key] });
      }
      if (method === "texts") {
        query.setQueryData<InitialState>(applicationKey, (old) => old && (!old.scope ||
          params.generation > old.scope.generation ? { ...old, scope: params } : old));
        invalidate({ queryKey: ["texts"] });
      }
      if (method === "game") {
        const running = selectionRunning;
        selectionRunning = undefined;
        query.setQueryData<InitialState>(applicationKey, (old) => {
          if (!old) return old;
          const changed = old.game?.cache_id !== params?.cache_id;
          return {
            ...old, game: params,
            game_running: running ?? (!changed && old.game_running),
            game_connected: !changed && old.game_connected,
            scope: (changed || running !== undefined) && old.scope
              ? { ...old.scope, game_id: params?.cache_id ?? "" }
              : old.scope,
          };
        });
      }
      if (method === "games")
        query.setQueryData<InitialState>(applicationKey, (old) => old && { ...old, games: params });
      if (method === "game_media") {
        const id = (params as { game_id: string }).game_id;
        invalidate({ queryKey: ["game-media", id] });
        invalidate({ queryKey: ["game-cover", id] });

      }
      if (method === "game_details") {
        const change = params as EventPayloads["game_details"];
        if (change.favorite !== undefined) {
          updateWorkFavorite(query, change.work_id, change.favorite);
          return;
        }
        if (change.version_label !== undefined) {
          updateVersionLabel(
            query,
            change.work_id,
            change.game_id,
            change.version_label,
          );
          return;
        }
        if (change.change === "records") {
          invalidate({ queryKey: ["game-statistics", change.work_id] });
          invalidate({ queryKey: ["playtime", change.work_id] });
          invalidate({ queryKey: ["library"] });
          return;
        }
        invalidate({ queryKey: ["game-details", change.work_id] });
        invalidate({ queryKey: ["library"] });
        if (!change.change || change.change === "media") {
          invalidate({ predicate: (q) => q.queryKey[0] === "game-media" &&
            (q.queryKey[2] === change.work_id || q.queryKey[1] === change.game_id) });
          if (change.game_id) invalidate({ queryKey: ["game-cover", change.game_id] });
        }
        if (!change.change) {
          invalidate({ queryKey: ["game-statistics", change.work_id] });
          invalidate({ queryKey: ["playtime", change.work_id] });
        }
      }
      if (["texts", "task", "game", "games", "settings"].includes(method))
        invalidate({ queryKey: ["translation-failures"] });
      if (method === "task")
        query.setQueryData<InitialState>(["application"], (old) =>
          old ? { ...old, task: params as Task } : old,
        );
      if (method === "game_status")
        query.setQueryData<InitialState>(["application"], (old) =>
          old
            ? {
                ...old,
                game_running: params.running,
                game_connected: params.running ? old.game_connected : false,
              }
            : old,
        );
      if (method === "game_connection")
        query.setQueryData<InitialState>(["application"], (old) =>
          old ? { ...old, game_connected: params.connected } : old,
        );
      if (method === "overlay")
        query.setQueryData<InitialState>(["application"], (old) =>
          old
            ? {
                ...old,
                overlay_visible: (params as { visible: boolean }).visible,
                overlay_passthrough:
                  (params as { passthrough?: boolean }).passthrough ?? false,
              }
            : old,
        );
      if (method === "status") {
        if (params.key === "status.game_running" || params.key === "status.selected_engine")
          selectionRunning = params.key === "status.game_running";
        query.setQueryData<InitialState>(["application"], (old) =>
          old
            ? {
                ...old,
                status:
                  typeof params === "string"
                    ? params
                    : (params as { message: string }).message,
              }
            : old,
        );
      }
      if (["game", "games", "game_status"].includes(method))
        invalidate({ queryKey: ["library"] });
      if (method === "plugins.lifecycle") {
        invalidate({ queryKey: ["plugins"] });
        refreshField("plugins.runtime");
        refreshField("translation.providers");
      }
      if (method === "characters") {
        const gameId = (params as { game_id: string }).game_id;
        invalidate({
          queryKey: ["characters", gameId],
        });
        invalidate({ queryKey: ["texts", gameId] });
      }
    }).then((value) => {
      if (disposed) value();
      else {
        off = value;
        updateLogInterest();
      }
    });
    return () => {
      disposed = true;
      updateLogInterest();
      unwatchCache();
      document.removeEventListener("visibilitychange", updateLogInterest);
      window.removeEventListener("focus", updateLogInterest);
      window.removeEventListener("blur", updateLogInterest);
      offFocus?.();
      cancelPending();
      off?.();
    };
  }, [query, onDisconnect, onError, onKeyExpired]);
}

type SaveState = {
  saving: boolean;
  error: string;
  drafts: Record<string, unknown>;
  patch: (field: string, value: unknown, immediate?: boolean) => void;
  flush: (only?: string[]) => Promise<boolean>;
};
const SettingsContext = createContext<SaveState | null>(null);
export function SettingsProvider({ children }: { children: ReactNode }) {
  const query = useQueryClient(),
    pending = useRef<Record<string, unknown>>({}),
    timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const chain = useRef(Promise.resolve(true));
  const versions = useRef<Record<string, number>>({});
  const errors = useRef(new Map<string, string>());
  const queued = useRef(0);
  const saved = () => errors.current.size === 0 && !Object.keys(pending.current).length && !queued.current;
  const [saving, setSaving] = useState(false),
    [error, setError] = useState("");
  const [drafts, setDrafts] = useState<Record<string, unknown>>({});
  const flush = (only?: string[]) => {
    if (!only) clearTimeout(timer.current);
    const fields = Object.fromEntries(
      Object.entries(pending.current).filter(
        ([key]) => !only || only.includes(key),
      ),
    );
    const keys = Object.keys(fields);
    if (!keys.length) return chain.current.then(saved);
    const submitted = { ...versions.current };
    const currentVersion = (key: string) => versions.current[key] === submitted[key];
    pending.current = Object.fromEntries(
      Object.entries(pending.current).filter(([key]) => !(key in fields)),
    );
    queued.current++;
    setSaving(true);
    chain.current = chain.current.then(async () => {
      try {
        const result = await call("settings.patch", { fields });
        mergeSettings(query, result.values, result.revision, true);
        const completed = keys.filter(currentVersion);
        for (const key of completed) errors.current.delete(key);
        setDrafts((current) =>
          Object.fromEntries(Object.entries(current).filter(
            ([key]) => !completed.includes(key) || !currentVersion(key),
          )),
        );
      } catch (err) {
        for (const key of keys.filter(currentVersion)) {
          pending.current[key] = fields[key];
          errors.current.set(key, String(err));
        }
      } finally {
        setSaving(--queued.current > 0);
        setError(Array.from(errors.current.values()).join("\n"));
      }
      return saved();
    });
    return chain.current;
  };
  const patch = (field: string, value: unknown, immediate = false) => {
    pending.current[field] = value;
    versions.current[field] = (versions.current[field] ?? 0) + 1;
    setDrafts((current) => ({ ...current, [field]: value }));
    clearTimeout(timer.current);
    if (immediate) void flush();
    else timer.current = setTimeout(() => void flush(), 600);
  };
  useEffect(
    () => () => {
      clearTimeout(timer.current);
      void flush();
    },
    [],
  );
  return (
    <SettingsContext.Provider value={{ saving, error, drafts, patch, flush }}>
      {children}
    </SettingsContext.Provider>
  );
}
export function useSettings() {
  const context = useContext(SettingsContext);
  if (!context) throw Error("SettingsProvider missing");
  return context;
}
export function useText() {
  const { data } = useApplication();
  const messages = data?.messages ?? fallbackMessages;
  return useCallback(
    (key: string, params: Record<string, string | number> = {}) => {
      let text = (messages as Record<string, string>)[key] || key;
      for (const [field, value] of Object.entries(params))
        text = text.replaceAll(`{${field}}`, String(value));
      return text
        .replace(/^[\p{Extended_Pictographic}\uFE0F\s]+/u, "")
        .replace(/[:：]$/, "");
    },
    [messages],
  );
}
