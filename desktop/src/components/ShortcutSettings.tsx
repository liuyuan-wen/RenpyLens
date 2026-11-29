import { useEffect, useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { isTauri } from "@tauri-apps/api/core";
import { AlertTriangle, RotateCcw, X } from "lucide-react";
import { native } from "../api";
import type { NativeShortcutIssues } from "../domain";
import { useApplication, useSettings, useText } from "../state";
import { usePlugins } from "../features/plugin-navigation";
import {
  captureShortcuts,
  eventShortcut,
  formatShortcut,
  shortcutConflicts,
  useShortcutHandlers,
  shortcutBindings,
  shortcutDefinitions,
} from "../shortcuts";
import { Button, ErrorState, Field, Group, IconButton, Input } from "../ui";

export default function ShortcutSettings({ only }: { only?: string[] } = {}) {
  const { data } = useApplication(),
    { data: plugins } = usePlugins(),
    { drafts, patch, error } = useSettings(),
    t = useText();
  const [search, setSearch] = useState("");
  const { data: nativeIssues = {} } = useQuery<NativeShortcutIssues>({
    queryKey: ["shortcut-status"],
    queryFn: async () =>
      isTauri()
        ? await native.window("shortcut_status")
        : {},
    retry: false,
  });
  const searchInput = useRef<HTMLInputElement>(null);
  useShortcutHandlers({
    application_search: {
      get enabled() {
        return Boolean(
          searchInput.current && !searchInput.current.closest("[hidden]"),
        );
      },
      run: () => searchInput.current?.focus(),
    },
  });
  if (!data) return null;
  const bindings = { ...shortcutBindings(data), ...(drafts.shortcuts ?? {}) } as Record<
    string,
    string
  >;
  const allActions = shortcutDefinitions(data, plugins);
  const label = (id: string) => allActions.find((action) => action.id === id)?.label ?? t(`settings.shortcut.${id}`);
  const actions = allActions.filter(
    (action) => !only || only.includes(action.id),
  );
  const conflicts = shortcutConflicts(allActions, bindings);
  const hasConflicts = Object.values(conflicts).some((items) => items.length);
  const query = search.trim().toLocaleLowerCase();
  const groupKey = (action: (typeof actions)[number]) => action.plugin_id ?? action.group;
  const groups = [...new Set(actions.map(groupKey))];
  const update = (action: string, value: string) =>
    patch("shortcuts", { ...bindings, [action]: value }, true);
  return (
    <>
      <div className="shortcut-toolbar">
        <Input
          ref={searchInput}
          aria-label={t("settings.shortcut_search")}
          placeholder={t("settings.shortcut_search")}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <Button
          onClick={() =>
            patch(
              "shortcuts",
              {
                ...bindings,
                ...Object.fromEntries(
                  actions.map((action) => [
                    action.id,
                    action.default,
                  ]),
                ),
              },
              true,
            )
          }
        >
          {t("settings.shortcut_restore_defaults")}
        </Button>
      </div>
      {data.capabilities.wayland && (
        <p className="muted">{t("desktop.wayland_limited")}</p>
      )}
      {error && Boolean(drafts.shortcuts) && !hasConflicts && (
        <ErrorState message={error} />
      )}
      {groups.map((group) => {
        const rows = actions.filter(
          (action) =>
            groupKey(action) === group &&
            (!query ||
              `${label(action.id)} ${bindings[action.id]} ${formatShortcut(bindings[action.id] ?? "", data.capabilities.platform === "macos" && action.scope !== "game")}`
                .toLocaleLowerCase()
                .includes(query)),
        );
        return rows.length ? (
          <Group
            key={group}
            title={rows[0].plugin_id ? rows[0].group : t(`settings.shortcut_group.${group}`)}
            description={rows[0].plugin_id ? undefined : t(`settings.shortcut_scope.${group}`)}
          >
            {rows.map((action) => (
              <ShortcutRecorder
                key={action.id}
                label={label(action.id)}
                value={bindings[action.id] ?? ""}
                defaultValue={action.default}
                portableMac={
                  action.scope !== "game" && data.capabilities.platform === "macos"
                }
                issue={
                  conflicts[action.id]?.length
                    ? {
                        label: t("settings.shortcut_conflict_badge"),
                        message: conflicts[action.id]
                          .map((other) =>
                            t("settings.shortcut_conflict", {
                              first: label(action.id),
                              second: label(other),
                            }),
                          )
                          .join("\n"),
                      }
                    : nativeIssues[action.id]?.binding === bindings[action.id]
                      ? {
                          label: t(
                            nativeIssues[action.id].kind === "conflict"
                              ? "settings.shortcut_conflict_badge"
                              : "settings.shortcut_unavailable",
                          ),
                          message: t("settings.shortcut_native_unavailable"),
                        }
                      : undefined
                }
                onChange={(value) => update(action.id, value)}
              />
            ))}
          </Group>
        ) : null;
      })}
    </>
  );
}

export function ShortcutRecorder({
  label,
  value,
  defaultValue,
  portableMac,
  issue,
  onChange,
}: {
  label: string;
  value: string;
  defaultValue: string;
  portableMac: boolean;
  issue?: { label: string; message: string };
  onChange: (value: string) => void;
}) {
  const t = useText(),
    [recording, setRecording] = useState(false),
    [error, setError] = useState("");
  const focused = useRef(false),
    ready = useRef(false);
  const input = useRef<HTMLInputElement>(null);
  const issueId = useId();
  const stop = () => {
    if (!focused.current) return;
    focused.current = false;
    ready.current = false;
    setRecording(false);
    void captureShortcuts(false).catch((error) => setError(String(error)));
  };
  useEffect(
    () => () => {
      if (focused.current) {
        focused.current = false;
        void captureShortcuts(false).catch(() => {});
      }
    },
    [],
  );
  useEffect(() => {
    const blur = () => input.current?.blur();
    window.addEventListener("blur", blur);
    return () => window.removeEventListener("blur", blur);
  }, []);
  return (
    <Field label={label} error={error}>
      <div className="shortcut-editor">
        {issue && (
          <span
            className="shortcut-conflict"
            id={issueId}
            title={issue.message}
            role="status"
          >
            <AlertTriangle size={14} aria-hidden="true" />
            {issue.label}
            <span className="sr-only">{issue.message}</span>
          </span>
        )}
        <div className="shortcut-input">
          <Input
            ref={input}
            aria-label={label}
            aria-invalid={Boolean(issue) || undefined}
            aria-describedby={issue ? issueId : undefined}
            data-shortcut-capture
            readOnly
            value={recording ? "…" : formatShortcut(value, portableMac)}
            placeholder={t("settings.shortcut_unassigned")}
            onFocus={() => {
              focused.current = true;
              setError("");
              setRecording(true);
              void captureShortcuts(true)
                .then(() => {
                  ready.current = focused.current;
                })
                .catch((error) => {
                  setError(String(error));
                });
            }}
            onBlur={stop}
            onKeyDown={(event) => {
              event.stopPropagation();
              if (
                event.key === "Tab" &&
                !event.ctrlKey &&
                !event.altKey &&
                !event.metaKey
              )
                return;
              event.preventDefault();
              if (event.key === "Escape") {
                event.currentTarget.blur();
                return;
              }
              if (
                !ready.current ||
                event.repeat ||
                event.nativeEvent.isComposing ||
                event.keyCode === 229
              )
                return;
              const chord = eventShortcut(event.nativeEvent, portableMac);
              if (!chord) return;
              onChange(chord);
              event.currentTarget.blur();
            }}
          />
          <IconButton
            label={`${label} · ${t("settings.shortcut_clear")}`}
            disabled={!value}
            onClick={() => onChange("")}
          >
            <X size={14} />
          </IconButton>
          <IconButton
            label={`${label} · ${t("settings.shortcut_restore_defaults")}`}
            disabled={value === defaultValue}
            onClick={() => onChange(defaultValue)}
          >
            <RotateCcw size={14} />
          </IconButton>
        </div>
      </div>
    </Field>
  );
}
