import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { matchQuery, useQuery, useQueryClient, type QueryFilters } from "@tanstack/react-query";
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
import type { EventPayloads } from "../../packages/protocol";
import fallbackMessages from "../../assets/locales/en_US.json";

export function useApplication() {
  return useQuery({
    queryKey: ["application"],
    queryFn: () => call("state.get"),
    staleTime: Infinity,
    retry: false,
  });
}
export function useCoreEvents(
  onDisconnect: () => void,
  onError: (message: string) => void,
) {
  const query = useQueryClient();
  useEffect(() => {
    let disposed = false;
    let off: (() => void) | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let pending: QueryFilters[] = [];
    const invalidate = (filters: QueryFilters) => {
      pending.push(filters);
      if (timer) return;
      timer = setTimeout(() => {
        timer = undefined;
        const filters = pending;
        pending = [];
        void query.invalidateQueries({ predicate: (entry) => filters.some((filter) => matchQuery(filter, entry)) });
      }, 60);
    };
    subscribe((...[method, params]) => {
      if (method === "disconnected") {
        onDisconnect();
        return;
      }
      if (method === "error") {
        onError((params as { message: string }).message);
        return;
      }
      if (method === "ready") {
        query.setQueryData(["application"], params);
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
      if (method === "fonts" || method === "settings") {
        for (const key of ["font-catalog", "font-downloads", "font-preview", "font-check", "font-picker-preview", "game-fonts", "game-font-preview"])
          invalidate({ queryKey: [key] });
      }
      if (method === "texts")
        invalidate({ queryKey: ["texts"] });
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
      if (method === "status")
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
      if (["settings", "game", "games", "plugins.lifecycle"].includes(method))
        invalidate({ queryKey: ["application"] });
      if (["game", "games", "game_status"].includes(method))
        invalidate({ queryKey: ["library"] });
      if (method === "settings" || method === "plugins.lifecycle")
        invalidate({ queryKey: ["plugins"] });
      if (method === "plugins.lifecycle")
        invalidate({ queryKey: ["plugin-runtime"] });
      if (method === "characters") {
        const gameId = (params as { game_id: string }).game_id;
        invalidate({
          queryKey: ["characters", gameId],
        });
        invalidate({ queryKey: ["texts", gameId] });
      }
      if (method === "log" || method === "log_batch")
        query.setQueryData<Log[]>(["logs"], (old) =>
          mergeLogs(
            old,
            method === "log" ? [params as Log] : (params as Log[]),
          ),
        );
    }).then((value) => {
      if (disposed) value();
      else off = value;
    });
    return () => {
      disposed = true;
      clearTimeout(timer);
      off?.();
    };
  }, [query, onDisconnect, onError]);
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
  const desired = useRef<Record<string, unknown>>({});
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
    if (!Object.keys(fields).length)
      return only
        ? chain.current.then(() => !only.some((key) => key in pending.current))
        : chain.current;
    pending.current = Object.fromEntries(
      Object.entries(pending.current).filter(([key]) => !(key in fields)),
    );
    setSaving(true);
    setError("");
    chain.current = chain.current.then(async () => {
      try {
        const result = await call("settings.patch", {
          fields,
        });
        setError("");
        query.setQueryData<InitialState>(["application"], (old) =>
          old ? { ...old, settings: result.values } : old,
        );
        if ("custom_openai_channels" in fields)
          void query.invalidateQueries({ queryKey: ["application"] });
        setDrafts((current) =>
          Object.fromEntries(
            Object.entries(current).filter(
              ([key, value]) => !(key in fields && value === fields[key]),
            ),
          ),
        );
        for (const [key, value] of Object.entries(fields)) {
          if (desired.current[key] === value) delete desired.current[key];
          if (pending.current[key] === value) delete pending.current[key];
        }
        return true;
      } catch (err) {
        const unchanged = Object.fromEntries(
          Object.entries(fields).filter(
            ([key, value]) => desired.current[key] === value,
          ),
        );
        pending.current = { ...unchanged, ...pending.current };
        setError(String(err));
        return false;
      } finally {
        setSaving(false);
      }
    });
    return chain.current;
  };
  const patch = (field: string, value: unknown, immediate = false) => {
    pending.current[field] = value;
    desired.current[field] = value;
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
