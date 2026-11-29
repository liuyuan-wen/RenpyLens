import React from 'react';
import { Button, Group } from '../ui';
import { native } from '../api';
import { Setting } from '../forms';
import { useSettings, useText } from '../state';
import type { InitialState, Plugin } from '../domain';
import type { SettingsSection } from './registry';
import { capabilityProvider, ownerAvailable, ownerGeneration } from './availability';
import FontSettings from './fonts';
import { PluginPanel, PluginSettings } from './plugins';

export type SettingsDestination = { page: string; section: string; provider?: string };
const serviceSettings = [
  { service: 'translation.names', page: 'translation', field: 'auto_collect_names' },
  { service: 'fonts.adaptation', page: 'translation', field: 'font_adaptation' },
  { service: 'builtin.channel', page: 'services', provider: 'builtin' },
] as const;
export const settingsSectionId = (owner: string, page: string) => `plugin-settings:${owner}:${page}`;
export function pluginSettingDestinations(data: InitialState | undefined, plugin: Plugin, inline = false): SettingsDestination[] {
  if (!ownerAvailable(data,plugin.id) || !plugin.enabled || plugin.compatible === false || plugin.error) return [];
  const pages = new Set<string>();
  for (const row of plugin.ui.settings ?? (plugin.settings.length ? [{page:'application', panel:undefined}] : [])) {
    if (!inline || row.panel) pages.add(row.page ?? 'application');
  }
  const result = [...pages].map(page => ({page,section:settingsSectionId(plugin.id,page)}));
  for (const row of serviceSettings) {
    if (capabilityProvider(data,row.service)?.plugin_id !== plugin.id) continue;
    if (!result.some(item => item.page === row.page)) result.push({page:row.page,section:'provider' in row ? `service:${row.provider}` : settingsSectionId(plugin.id,row.page),...('provider' in row ? {provider:row.provider} : {})});
  }
  return result;
}

function PluginSettingsGroup({plugin, page, services}:{plugin:Plugin;page:string;services:string[]}) {
  const t=useText(), settings=useSettings(), [error,setError]=React.useState('');
  const declarations=(plugin.ui.settings ?? (plugin.settings.length ? [{id:'settings',name:plugin.name,fields:plugin.settings.map(field=>field.id)}] : []))
    .filter(row => (row.page ?? 'application') === page);
  const fields=new Set(declarations.flatMap(row => row.fields ?? []));
  const windows=[...new Set(declarations.flatMap(row => row.window ? [row.window] : []))];
  const panels=[...new Set(declarations.flatMap(row => row.panel ? [row.panel] : []))];
  const fontAdaptation = services.includes('fonts.adaptation');
  const collectNames = services.includes('translation.names');
  let description: string | undefined = plugin.description;
  if (services.length === 1 && declarations.length === 0) {
    if (collectNames) description = undefined;
    if (fontAdaptation) description = t('fonts.hint');
  }
  return <Group title={plugin.name} description={description}>
    {collectNames && <Setting field="auto_collect_names" label={t('settings.auto_collect_names')} hint={t('settings.auto_collect_names_tip')} type="switch" />}
    {fontAdaptation && <FontSettings contained />}
    {!!fields.size && <PluginSettings plugin={{...plugin,settings:plugin.settings.filter(field=>fields.has(field.id))}} />}
    {panels.map(id => {const panel=plugin.ui.panels?.find(row=>row.id===id);return panel?<PluginPanel key={id} plugin={plugin} panel={panel}/>:null;})}
    {windows.map(id => <Button key={id} onClick={()=>void (async()=>{
      if (!(await settings.flush())) return;
      try {await native.pluginWindow(plugin.id,id);} catch(reason){setError(String(reason));}
    })()}>{plugin.ui.windows?.find(row=>row.id===id)?.name ?? t('plugins.settings')}</Button>)}
    {error && <p role="alert">{error}</p>}
  </Group>;
}

export function pluginSettingsSections(data: InitialState | undefined, plugins: Plugin[]): Map<string,SettingsSection[]> {
  const result=new Map<string,SettingsSection[]>();
  for (const plugin of plugins) {
    const rows=pluginSettingDestinations(data,plugin).filter(row=>row.page!=='services').map(destination=>{
      const services=serviceSettings.filter(row=>row.page===destination.page && capabilityProvider(data,row.service)?.plugin_id===plugin.id).map(row=>row.service);
      return {id:destination.section,page:destination.page as 'application'|'translation',owner:plugin.id,label:plugin.name,
        generation:ownerGeneration(data,plugin.id),render:React.Fragment,
        content:<PluginSettingsGroup plugin={plugin} page={destination.page} services={services}/>};
    });
    if (rows.length) result.set(plugin.id,rows);
  }
  return result;
}
