// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { UiProvider } from '@renpylens/ui';
import { call, subscribe } from '../api';
import { SettingsProvider } from '../state';
import { ModulePage, type ModuleServices } from './index';
import { pluginPageId, usePluginModules } from './plugin-navigation';
import type { InitialState, Plugin } from '../domain';

vi.mock('../api',()=>({call:vi.fn(),subscribe:vi.fn()}));
afterEach(()=>{cleanup();vi.resetAllMocks();});

test('external page keeps its input on same generation and other owner refresh, then resets on replacement',async()=>{
  window.matchMedia=vi.fn().mockReturnValue({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()});
  let plugin:Plugin={id:'author.page-refresh',name:'Author page',version:'1.0.0',enabled:true,compatible:true,
    description:'',usage:'',error:'',path:'',template:false,translators:[],builtin:false,restart_required:false,
    settings:[{id:'note',type:'text',label:'Page note'}],commands:[],values:{note:'saved'},
    ui:{pages:[{id:'editor',name:'Editor',capabilities:['settings.read','settings.write'],content:[{type:'field',field:'note'}]}]}};
  const other={...plugin,id:'author.other-page',ui:{}};
  const id=pluginPageId(plugin.id,'editor');
  const state={locale:'en_US',settings:{plugins:{[plugin.id]:{enabled:true}}},runtime:{
    states:{[plugin.id]:'ready'},available:{},contributions:{settings:[],sections:[],pages:[{id,plugin_id:plugin.id,kind:'external',name:'Editor',generation:1}]}}} as unknown as InitialState;
  const query=new QueryClient({defaultOptions:{queries:{retry:false}}});
  query.setQueryData(['application'],state);query.setQueryData(['plugins'],[plugin,other]);
  vi.mocked(subscribe).mockResolvedValue(()=>{});
  vi.mocked(call).mockImplementation(async(method,params:any)=>{
    if(method==='state.get')return state as never;
    if(method==='plugins.list')return [plugin,other] as never;
    if(method==='plugins.web_call'){
      if(params.method==='context.get')return {plugin_id:plugin.id,locale:'en_US',theme:'light',scope:{}} as never;
      if(params.method==='settings.get')return {values:plugin.values,options:{}} as never;
      if(params.method==='settings.patch')return {values:params.params.fields,options:{}} as never;
    }
    return {} as never;
  });
  const services={registerSave:vi.fn(),navigate:vi.fn().mockResolvedValue(undefined)} as unknown as ModuleServices;
  function Harness(){usePluginModules();return <ModulePage id={id} services={services}/>;}
  render(<QueryClientProvider client={query}><UiProvider text={key=>key}><SettingsProvider>
    <React.Suspense fallback="Loading"><Harness/></React.Suspense>
  </SettingsProvider></UiProvider></QueryClientProvider>);
  const input=await screen.findByRole('textbox',{name:'Page note'});
  await waitFor(()=>expect(input).toHaveProperty('value','saved'));
  fireEvent.change(input,{target:{value:'local page draft'}});input.focus();
  plugin={...plugin,name:'Updated author',values:{note:'new server value'},settings:[{...plugin.settings[0],label:'Updated page note'}],
    ui:{pages:[{...plugin.ui.pages![0],name:'Updated editor'}]}};
  await act(async()=>{query.setQueryData(['plugins'],[plugin,other]);});
  await screen.findByRole('heading',{name:'Updated editor'});
  expect(screen.getByRole('textbox',{name:'Updated page note'})).toBe(input);
  expect(document.activeElement).toBe(input);expect(input).toHaveProperty('value','local page draft');
  await act(async()=>{query.setQueryData(['plugins'],[plugin,{...other,values:{note:'Other owner updated'}}]);});
  expect(screen.getByRole('textbox',{name:'Updated page note'})).toBe(input);
  expect(document.activeElement).toBe(input);expect(input).toHaveProperty('value','local page draft');
  await act(async()=>{query.setQueryData(['application'],{...state,runtime:{...state.runtime,
    contributions:{...state.runtime!.contributions,pages:[{...state.runtime!.contributions.pages![0],generation:2}]}}});});
  await waitFor(()=>expect(screen.getByRole('textbox',{name:'Updated page note'})).not.toBe(input));
  const replacement=screen.getByRole('textbox',{name:'Updated page note'});
  await waitFor(()=>expect(replacement).toHaveProperty('value','new server value'));
  query.clear();
});
