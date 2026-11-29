import type { InitialState } from '../domain';

export function pluginAccessDenied(access?: {allowed:boolean}) {
  return access?.allowed === false;
}

/** Runtime facts, never the list of declared provider candidates. */
export function ownerAvailable(data: InitialState | undefined, owner: string) {
  const configuration=data?.settings.plugins as Record<string,{enabled?:boolean}> | undefined;
  return configuration?.[owner]?.enabled !== false && data?.runtime?.states[owner] === 'ready';
}
export function translationProviderAvailable(data: InitialState | undefined, provider: {id:string;protocol:string}) {
  if (provider.protocol === 'builtin') return !!capabilityProvider(data,'builtin.channel');
  if (provider.protocol === 'plugin') return ownerAvailable(data,provider.id.split(':')[1]);
  return true;
}
export function capabilityProvider(data: InitialState | undefined, service: string) {
  const provider = data?.runtime?.available?.[service];
  return provider && ownerAvailable(data, provider.plugin_id) ? provider : undefined;
}

export function ownerGeneration(data: InitialState | undefined, owner: string) {
  return Object.values(data?.runtime?.available ?? {}).find(row=>row.plugin_id===owner)?.generation
    ?? data?.runtime?.contributions.settings?.find(row=>row.plugin_id===owner)?.generation
    ?? data?.runtime?.contributions.sections?.find(row=>row.plugin_id===owner)?.generation
    ?? data?.runtime?.contributions.pages?.find(row=>row.plugin_id===owner)?.generation;
}
