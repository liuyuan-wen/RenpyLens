import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Blocks } from "lucide-react";
import { uiModules, uiSettings } from "./registry";
import { call } from "../api";
import type { Plugin } from "../domain";
import { useApplication } from "../state";
import type { BuiltinModule } from './registry';
import { pluginSettingsSections } from './plugin-settings';
import { ownerAvailable } from './availability';
const renderers = Object.values(import.meta.glob<{ modules?: BuiltinModule[] }>("../builtin-plugins/*.tsx", { eager: true }))
  .flatMap((module) => module.modules ?? []);
const rendererOrder = new Map(renderers.map(({ id }, index) => [id, index]));

export function orderNavigation(modules: readonly BuiltinModule[]): BuiltinModule[] {
  return [...modules].sort((a, b) => {
    const rank = (rendererOrder.get(a.id) ?? renderers.length) - (rendererOrder.get(b.id) ?? renderers.length);
    // Keep each external plugin's declared page order and group by its stable ID.
    return rank || a.id.split(":", 2).join(":").localeCompare(b.id.split(":", 2).join(":"));
  });
}

export function usePlugins() {
  const { data } = useApplication();
  return useQuery({
    queryKey: ["plugins"],
    queryFn: () => call("plugins.list"),
    enabled: Boolean(data),
  });
}
export function pluginPageId(pluginId: string, pageId: string) {
  return `plugin:${encodeURIComponent(pluginId)}:${encodeURIComponent(pageId)}`;
}
const PluginPage = React.lazy(() => import("./plugins").then((module) => ({ default: module.PluginPage })));
const ExternalPluginPage: BuiltinModule['page'] = ({services,module}) => <PluginPage id={module.id}
  registerSave={services.registerSave} navigate={services.navigate} />;
export function usePluginModules() {
  const registered=React.useRef<Array<()=>void>>([]);
  React.useEffect(()=>()=>{registered.current.forEach(release=>release());},[]);
  const { data } = useApplication();
  const plugins = usePlugins();
  const contributions = data?.runtime?.contributions;
  const contributionKey = JSON.stringify(contributions);
  React.useEffect(() => {
    const owners = new Map<string, BuiltinModule[]>();
    const settings = pluginSettingsSections(data, plugins.data ?? []);
    for (const page of contributions?.pages ?? []) {
      if (!ownerAvailable(data,page.plugin_id)) continue;
      const owner = String(page.plugin_id), id = String(page.id);
      const renderer: BuiltinModule | undefined = page.kind === 'external' ? {
        id, icon: Blocks, label: String(page.name),
        page: ExternalPluginPage,
      } : renderers.find((renderer) => renderer.id === page.renderer);
      if (renderer) owners.set(owner, [...(owners.get(owner) ?? []), {...renderer,generation:page.generation}]);
      if (renderer?.settings) settings.set(owner,[...(settings.get(owner) ?? []), ...renderer.settings.map((row) => (
        {...row, id:owner+':'+row.id, owner, label:row.label ?? String(page.name), generation:page.generation}
      ))]);
    }
    const releases = [...[...owners].map(([owner, rows]) => uiModules.register(owner, rows)),
      ...[...settings].map(([owner, rows]) => uiSettings.register(owner,rows))];
    // Replace retained owners before releasing removed owners, without an empty snapshot.
    registered.current.forEach(release=>release());
    registered.current=releases;
  }, [contributionKey, plugins.data, data?.runtime?.available, data?.runtime?.states, data?.settings.plugins]);
}
