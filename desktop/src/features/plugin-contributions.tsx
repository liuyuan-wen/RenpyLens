import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { SettingControl } from '@renpylens/web-sdk/react';
import { call, native } from '../api';
import { useApplication, useSettings, useText } from '../state';
import { Button, Dialog, ErrorState, Field, Progress } from '../ui';
import { usePlugins } from './plugin-navigation';
import { PluginPanel } from './plugins';
import type { Plugin } from '../domain';

export type Placement='home'|'library.game'|'library.details'|'workbench'|'texts'|'translation.services'|'settings';
export type ContributionContext={ game_id?:string;target_lang?:string;sources?:string[];ids?:string[] };
type Action={id:string;name:string;command_id?:string;window_id?:string;plugin_id:string;generation:number};

function PluginAction({action,plugin,context}:{action:Action;plugin:Plugin;context:ContributionContext}) {
  const {flush}=useSettings(),t=useText();
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const [captured,setCaptured]=useState<ContributionContext>();
  const [inputs,setInputs]=useState<Record<string,unknown>>({});
  const [taskId,setTaskId]=useState('');
  const command=plugin.commands.find(row=>row.id===action.command_id);
  const id=decodeURIComponent(action.id.split(':').at(-1)??action.id);
  const declaration=plugin.ui.actions?.find(row=>row.id===id)
    ??plugin.ui.home_actions?.find(row=>row.id===id);
  const name=declaration?.name
    ??plugin.ui.toolbar?.find(row=>(row.id??row.command)===id)?.name
    ??action.name;
  const stateField=declaration?.state?.game_setting;
  const games=plugin.values?.games as Record<string,Record<string,unknown>>|undefined;
  const enabled=!!context.game_id && !!stateField && games?.[context.game_id]?.[stateField]===true;
  const label=stateField?t(enabled?'plugins.action_on':'plugins.action_off',{name}):name;
  const task=useQuery({queryKey:['plugin-task',plugin.id,taskId],enabled:!!taskId,
    queryFn:()=>call('plugins.task',{plugin_id:plugin.id,task_id:taskId}),
    refetchInterval:query=>['running','cancelling'].includes(String(query.state.data?.state))?300:false});
  const execute=async (scope:ContributionContext,values:Record<string,unknown>)=>{
    setBusy(true);setError('');
    try {
      if(!(await flush()))return;
      if(action.window_id)await native.pluginWindow(plugin.id,action.window_id,scope);
      else {
        const result=await call('plugins.command',{plugin_id:plugin.id,command_id:action.command_id!,inputs:values,context:scope});
        setTaskId(String(result.id));setCaptured(undefined);
      }
    }catch(reason){setError(String(reason));}finally{setBusy(false);}
  };
  const active=['running','cancelling'].includes(String(task.data?.state));
  const unavailable=command && command.scope!=='application' && (!context.game_id || command.scope==='text' && !context.sources?.length);
  if(unavailable)return null;
  return <>
    <Button disabled={busy||active} onClick={()=>{
      const fixed={...context,sources:context.sources?[...context.sources]:undefined};
      if(command?.inputs?.length){setCaptured(fixed);setInputs(Object.fromEntries(command.inputs.map(field=>[field.id,field.default??(field.type==='boolean'?false:field.type==='multiselect'?[]:'')])));}
      else void execute(fixed,{});
    }}>{label}</Button>
    {active&&<span role="status" className="plugin-action-progress"><Progress value={Number(task.data?.progress)||0} total={Number(task.data?.total)||1} label={String(task.data?.message??"")}/><Button variant="ghost" onClick={()=>void call('plugins.cancel_task',{plugin_id:plugin.id,task_id:taskId}).catch(reason=>setError(String(reason)))}>{t('common.cancel')}</Button></span>}
    {(error||task.data?.error)&&<ErrorState message={error||String(task.data?.error)}/>}
    <Dialog open={!!captured} onOpenChange={open=>!open&&setCaptured(undefined)} title={name}>
      {command?.inputs?.map(field=><Field key={field.id} label={field.label??field.id} hint={field.hint}><SettingControl field={field} value={inputs[field.id]} onChange={value=>setInputs(old=>({...old,[field.id]:value}))}/></Field>)}
      {error&&<ErrorState message={error}/>}
      <div className="dialog-footer"><Button disabled={busy} onClick={()=>setCaptured(undefined)}>{t('common.cancel')}</Button><Button variant="primary" disabled={busy} onClick={()=>captured&&void execute(captured,inputs)}>{t('common.confirm')}</Button></div>
    </Dialog>
  </>;
}

export function PluginActions({placement,context={}}:{placement:Placement;context?:ContributionContext}) {
  const {data}=useApplication(),plugins=usePlugins();
  const scope={game_id:data?.game?.cache_id,target_lang:data?.settings.target_lang,...context};
  const rows=(data?.runtime?.contributions.actions??[]).filter(row=>row.placement===placement);
  return <>{rows.map(action=>{
    const plugin=plugins.data?.find(row=>row.id===action.plugin_id);
    return plugin?<PluginAction key={action.id+':'+action.generation} action={action} plugin={plugin} context={scope}/>:null;
  })}</>;
}

export function PluginSections({placement,context={}}:{placement:Placement;context?:ContributionContext}) {
  const {data}=useApplication(),plugins=usePlugins();
  return <>{(data?.runtime?.contributions.sections??[]).filter(row=>row.placement===placement).map(row=>{
    const plugin=plugins.data?.find(plugin=>plugin.id===row.plugin_id);
    const panel=plugin?.ui.panels?.find(panel=>panel.id===row.panel_id);
    return plugin&&panel?<PluginPanel key={row.id+':'+row.generation+':'+context.game_id} plugin={plugin} panel={panel} context={context}/>:null;
  })}</>;
}
