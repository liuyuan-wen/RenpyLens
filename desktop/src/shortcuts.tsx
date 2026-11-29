import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  type ReactNode,
} from "react";
import { isTauri } from "@tauri-apps/api/core";
import { call, native } from "./api";
import type { InitialState, Plugin, ShortcutAction } from "./domain";
import { useApplication, useText } from "./state";

type Handler = { run: () => unknown; enabled?: boolean };
type Handlers = Record<string, Handler>;
type Register = (
  id: string,
  owner: symbol,
  handler: (() => Handler) | null,
) => void;
const ShortcutContext = createContext<Register | null>(null);
export function shortcutDefinitions(
  data: InitialState,
  plugins: Pick<Plugin, "id" | "name" | "ui">[] = [],
): Array<ShortcutAction & {label?: string; plugin_id?: string}> {
  const rows = [
    ...data.shortcut_actions,
    ...(data.runtime?.contributions.shortcuts ?? []).map((row) => {
      const plugin = plugins.find((plugin) => plugin.id === row.plugin_id);
      if (!plugin) return row;
      const id = decodeURIComponent(row.id.split(":").at(-1)!);
      return {
        ...row,
        group: plugin.name,
        label: plugin.ui.shortcuts?.find((shortcut) => shortcut.id === id)?.name ?? row.label,
      };
    }),
  ];
  const overlap = (left:string, right:string) => left === 'native' || right === 'native' || left === right ||
    (left === 'application' && right.startsWith('workbench')) || (right === 'application' && left.startsWith('workbench'));
  return rows.map(row => ({...row,conflicts_with:rows.filter(other => other.id !== row.id && overlap(row.scope,other.scope)).map(other => other.id)}));
}
export function shortcutBindings(data: InitialState) {
  return {...Object.fromEntries((data.runtime?.contributions.shortcuts ?? []).map((row) => [row.id,row.default])),
    ...data.settings.shortcuts};
}
const keyNames: Record<string, string> = {
  " ": "Space",
  Escape: "Esc",
  Delete: "Del",
  Insert: "Ins",
  PageUp: "PgUp",
  PageDown: "PgDown",
  ArrowUp: "Up",
  ArrowDown: "Down",
  ArrowLeft: "Left",
  ArrowRight: "Right",
  Return: "Enter",
};
const shiftedKeys: Record<string, string> = Object.fromEntries(
  [...'~!@#$%^&*()_+{}|:"<>?'].map((key, index) => [
    key,
    "`1234567890-=[]\\;',./"[index],
  ]),
);

export function eventShortcut(
  event: Pick<
    KeyboardEvent,
    "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey"
  >,
  portableMac = false,
) {
  if (
    [
      "Control",
      "Meta",
      "Alt",
      "Shift",
      "AltGraph",
      "Dead",
      "Unidentified",
      "Process",
    ].includes(event.key)
  )
    return "";
  const key =
    shiftedKeys[event.key] ??
    keyNames[event.key] ??
    (event.key.length === 1 ? event.key.toUpperCase() : event.key);
  const shift = event.shiftKey || Boolean(shiftedKeys[event.key]);
  return [
    ...["Meta", "Ctrl", "Alt", "Shift"].filter(
      (_, index) =>
        (portableMac
          ? [event.ctrlKey, event.metaKey, event.altKey, shift]
          : [event.metaKey, event.ctrlKey, event.altKey, shift])[index],
    ),
    key,
  ].join("+");
}

export function formatShortcut(value: string, portableMac: boolean) {
  if (!portableMac) return value;
  return value
    .replace(/Meta\+/g, "⌃")
    .replace(/Ctrl\+/g, "⌘")
    .replace(/Alt\+/g, "⌥")
    .replace(/Shift\+/g, "⇧");
}

export function shortcutConflicts(
  actions: ShortcutAction[],
  bindings: Record<string, string>,
) {
  return Object.fromEntries(
    actions.map((action) => [
      action.id,
      (action.conflicts_with ?? []).filter(
        (other) =>
          Boolean(bindings[action.id]) &&
          bindings[action.id].toLowerCase() === bindings[other]?.toLowerCase(),
      ),
    ]),
  );
}

let captureRequests = Promise.resolve();
export function captureShortcuts(active: boolean) {
  if (!isTauri()) return Promise.resolve();
  const next = captureRequests.then(() =>
    native.window("shortcut_capture", active),
  );
  captureRequests = next.then(
    () => {},
    () => {},
  );
  return next;
}

export function ShortcutProvider({
  children,
  onError,
}: {
  children: ReactNode;
  onError?: (message: string) => void;
}) {
  const { data } = useApplication();
  const registry = useRef(
    new Map<string, { owner: symbol; handler: () => Handler }>(),
  );
  const latest = useRef({ data, onError });
  latest.current = { data, onError };
  useEffect(() => {
    const running = new Set<string>();
    const keydown = (event: KeyboardEvent) => {
      const { data, onError } = latest.current;
      if (
        !data ||
        event.defaultPrevented ||
        event.isComposing ||
        event.keyCode === 229
      )
        return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest("[data-shortcut-capture], [inert]")) return;
      // Modal controls own keyboard input while open; inactive mounted panels never register an enabled handler.
      if (
        [
          ...document.querySelectorAll(
            '[role="dialog"], [role="menu"][data-state="open"], [role="listbox"]',
          ),
        ].some((element) => !element.closest('[hidden], [aria-hidden="true"]'))
      )
        return;
      const chord = eventShortcut(
        event,
        data.capabilities.platform === "macos",
      );
      const bindings = shortcutBindings(data);
      for (const definition of shortcutDefinitions(data)) {
        if (
          ["native", "game"].includes(definition.scope) ||
          !chord ||
          chord !== bindings[definition.id]
        )
          continue;
        if (
          target?.closest(
            'input, textarea, [contenteditable="true"], [role="combobox"]',
          ) &&
          (!definition.allow_in_input ||
            (!event.ctrlKey &&
              !event.metaKey &&
              !event.altKey &&
              !/^F\d{1,2}$/.test(event.key)))
        )
          continue;
        const contribution = data.runtime?.contributions.shortcuts?.find((row) => row.id === definition.id);
        const handler = registry.current.get(definition.id)?.handler() ?? (contribution?.scope === 'application' ? {
          enabled:!['running','cancelling'].includes(data.task.state),
          run:() => call('tasks.start',{kind:'plugin',options:{plugin_id:contribution.plugin_id,command_id:contribution.command_id}}),
        } : undefined);
        if (!handler || handler.enabled === false) continue;
        event.preventDefault();
        if (event.repeat || running.has(definition.id)) return;
        running.add(definition.id);
        Promise.resolve()
          .then(handler.run)
          .catch((error) => onError?.(String(error)))
          .finally(() => running.delete(definition.id));
        return;
      }
    };
    window.addEventListener("keydown", keydown);
    return () => window.removeEventListener("keydown", keydown);
  }, []);
  const register = useRef<Register>((id, owner, handler) => {
    if (handler) registry.current.set(id, { owner, handler });
    else if (registry.current.get(id)?.owner === owner)
      registry.current.delete(id);
  });
  return (
    <ShortcutContext.Provider value={register.current}>
      {children}
    </ShortcutContext.Provider>
  );
}

export function useShortcutHandlers(handlers: Handlers) {
  const register = useContext(ShortcutContext),
    latest = useRef(handlers);
  latest.current = handlers;
  const ids = Object.keys(handlers).join(",");
  useLayoutEffect(() => {
    const owner = Symbol();
    for (const id of ids.split(",").filter(Boolean))
      register?.(id, owner, () => latest.current[id]);
    return () => {
      for (const id of ids.split(",").filter(Boolean))
        register?.(id, owner, null);
    };
  }, [register, ids]);
}

export function useShortcutTitle() {
  const { data } = useApplication(),
    t = useText();
  return (action: string, label = t(`settings.shortcut.${action}`)) => {
    const bindings = (data ? shortcutBindings(data) : {}) as Record<
      string,
      string
    >;
    const value = formatShortcut(
      bindings[action] ?? "",
      data?.capabilities?.platform === "macos" &&
        (data ? shortcutDefinitions(data).find(row => row.id === action)?.scope !== 'game' : true),
    );
    return value ? `${label} (${value})` : label;
  };
}
