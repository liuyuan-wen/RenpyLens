import React, { useCallback, useMemo, useRef } from "react";
import { ErrorState, Group, Loading, PageHeader } from "@renpylens/ui";
import { createHost, type Definition } from "@renpylens/web-sdk";
import {
  DeclarativePanel,
  PluginProvider,
  SettingsForm,
} from "@renpylens/web-sdk/react";
import { call, subscribe } from "../api";
import type { Plugin } from "../domain";
import { useModuleSave } from "./saves";
import { ModuleBoundary } from "./index";
import { usePlugins } from "./plugin-navigation";
import { PluginFrame } from "./plugin-frame";
import { useApplication } from '../state';
import { ownerAvailable, ownerGeneration } from './availability';

function useHost(pluginId: string, panelId: string, context?: import("./plugin-contributions").ContributionContext) {
  const {data}=useApplication();
  const generation=ownerGeneration(data,pluginId);
  const ready=ownerAvailable(data,pluginId);
  const current=useRef({generation,ready});current.current={generation,ready};
  return useMemo(
    () =>
      createHost(
        (method, params = {}) => {
          if (!current.current.ready || current.current.generation !== generation) return Promise.reject(new Error('Plugin settings generation has expired'));
          return call("plugins.web_call", {
            plugin_id: pluginId,
            panel_id: panelId,
            method,
            context,
            ...(generation !== undefined ? {generation} : {}),
            params: method === "tasks.start" && context ? {...params,context} : params,
          });},
        async (name, listener) =>
          subscribe((...[method, params]) => {
            if (name==='plugin-event'&&method === 'plugin.task') {
              const task=params.task;
              if(task.plugin_id===pluginId&&(!task.panel_id||task.panel_id===panelId))listener({payload:{method:'task',params:task}});
              return;
            }
            if (
              name === "plugin-context" &&
              ["settings", "game", "games"].includes(method)
            ) {
              void call("plugins.web_call", {
                plugin_id: pluginId,
                panel_id: panelId,
                method: "context.get",
                context,
                params: {},
              })
                .then((payload) => listener({ payload }))
                .catch(() => {});
            } else if (name === "plugin-event") {
              if (method === "task") {
                const task = params as {
                  plugin_id?: string;
                  panel_id?: string;
                };
                if (
                  task.plugin_id !== pluginId ||
                  (task.panel_id && task.panel_id !== panelId)
                )
                  return;
              } else if (!["settings", "texts"].includes(method)) return;
              listener({
                payload: {
                  method,
                  params: method === "settings" ? {} : params,
                },
              });
            }
          }),
      ),
    [pluginId, panelId, generation, ready, JSON.stringify(context)],
  );
}
export function PluginPage({
  id,
  registerSave,
  navigate,
}: {
  id: string;
  registerSave: (id: string, save: (() => Promise<boolean>) | null) => void;
  navigate: (id: string) => Promise<void>;
}) {
  const { data, error } = usePlugins(),
    [prefix, encodedPlugin, encodedPage] = id.split(":"),
    pluginId = decodeURIComponent(encodedPlugin),
    pageId = decodeURIComponent(encodedPage);
  const plugin = data?.find(
      (p) => p.id === pluginId && p.enabled && p.compatible !== false,
    ),
    page = plugin?.ui?.pages?.find((p) => p.id === pageId);
  const host = useHost(pluginId, pageId),
    latest = useRef(registerSave);
  latest.current = registerSave;
  const register = useCallback(
    (save: (() => Promise<boolean>) | null) => latest.current(id, save),
    [id],
  );
  React.useEffect(() => {
    if (data && !page) void navigate("home");
  }, [data, page]);
  const last = useRef<Definition | undefined>(undefined);
  const definition = useMemo<Definition | undefined>(
    () =>
      plugin && page
        ? { settings: plugin.settings, commands: plugin.commands, panel: page }
        : last.current,
    [plugin, page],
  );
  if (definition) last.current = definition;
  if (error) return <ErrorState message={String(error)} />;
  if (!definition) return <Loading />;
  if (definition.panel.entry) return <PluginFrame key={id} pluginId={pluginId} pageId={pageId}
    registerSave={register} close={() => void navigate("home")} />;
  return (
    <ModuleBoundary key={id}>
      <div className="page-scroll">
        <PageHeader title={definition.panel.name} />
        <PluginProvider
          key={id}
          host={host}
          definition={definition}
          registerSave={register}
        >
          <DeclarativePanel />
        </PluginProvider>
      </div>
    </ModuleBoundary>
  );
}
export function PluginSettings({ plugin, sectionId = "__settings" }: { plugin: Plugin; sectionId?: string }) {
  const host = useHost(plugin.id, "__settings"),
    registerSave = useModuleSave(`plugin-settings:${plugin.id}:${sectionId}`);
  const definition = useMemo<Definition>(
    () => ({
      settings: plugin.settings,
      commands: plugin.commands,
      panel: {
        id: "__settings",
        name: plugin.name,
        capabilities: ["settings.read", "settings.write"],
        content: [],
      },
    }),
    [plugin],
  );
  return (
    <PluginProvider
      draftKey={`settings:${plugin.id}:${sectionId}`}
      host={host}
      definition={definition}
      registerSave={registerSave}
    >
      <SettingsForm />
    </PluginProvider>
  );
}
export function PluginSettingsSection({ section }: { section: {id:string;plugin_id:string;name:string;fields:string[]} }) {
  const { data } = usePlugins();
  const plugin = data?.find((row) => row.id === section.plugin_id);
  return plugin ? <Group title={section.name}><PluginSettings sectionId={section.id} plugin={{...plugin,settings:plugin.settings.filter((row) => section.fields.includes(row.id))}} /></Group> : null;
}
export function PluginPanel({
  plugin,
  panel,
  context,
}: {
  plugin: Plugin;
  context?: import("./plugin-contributions").ContributionContext;
  panel: import("@renpylens/web-sdk").PluginPage;
}) {
  const host = useHost(plugin.id, panel.id, context),
    registerSave = useModuleSave(`plugin-panel:${plugin.id}:${panel.id}`);
  const definition = useMemo<Definition>(
    () => ({ settings: plugin.settings, commands: plugin.commands, panel }),
    [plugin, panel],
  );
  if (panel.entry) return <PluginFrame pluginId={plugin.id} pageId={panel.id} context={context} registerSave={registerSave} close={() => {}} />;
  return (
    <PluginProvider
      draftKey={`panel:${plugin.id}:${panel.id}`}
      host={host}
      definition={definition}
      registerSave={registerSave}
    >
      <DeclarativePanel />
    </PluginProvider>
  );
}
