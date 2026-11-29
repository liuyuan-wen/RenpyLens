// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { UiProvider } from '@renpylens/ui';
import { SettingsProvider } from '../state';
import { call, subscribe } from '../api';
import { pluginSettingDestinations, pluginSettingsSections } from './plugin-settings';
import { capabilityProvider } from './availability';
import { ModuleSettings } from './index';
import { ModuleSaveContext, SaveRegistry } from './saves';
import { usePluginModules } from './plugin-navigation';
import type { InitialState, Plugin } from '../domain';
import messages from '../../../assets/locales/en_US.json';

vi.mock('../components/FontPicker',()=>({default:()=> <div data-testid="open-font-picker">Open font picker</div>}));
vi.mock('../api',()=>({call:vi.fn(),subscribe:vi.fn(),native:{pluginWindow:vi.fn()}}));
afterEach(()=>{cleanup();vi.resetAllMocks();});
const plugin=(id='author.settings'):Plugin=>({id,name:'Localized author settings',version:'1.0.0',description:'',usage:'',path:'',template:false,translators:[],enabled:true,compatible:true,error:'',settings:[],commands:[],ui:{},values:{},builtin:false,restart_required:false});
function state(owner='author.settings'):InitialState {
  return {settings:{plugins:{[owner]:{enabled:true}}},locale:'en_US',runtime:{states:{[owner]:'ready'},available:{},contributions:{settings:[{id:`plugin:${owner}:settings`,plugin_id:owner,generation:1,name:'Old activation name',fields:['token']}],pages:[],sections:[]}}} as unknown as InitialState;
}
test('declared candidates, disabled, failed and incompatible providers never expose settings',()=>{
  const p=plugin(),s=state();p.settings=[{id:'token',type:'text'}];
  expect(pluginSettingDestinations(s,p)).toHaveLength(1);
  for (const status of ['failed','activating','discovered','stopped']) {
    s.runtime!.states[p.id]=status;expect(pluginSettingDestinations(s,p)).toEqual([]);
  }
  s.runtime!.states[p.id]='ready';
  expect(pluginSettingDestinations(s,{...p,enabled:false})).toEqual([]);
  expect(pluginSettingDestinations(s,{...p,compatible:false})).toEqual([]);
  s.runtime!.providers={'translation.prefetch':[p.id]};s.runtime!.bindings={'translation.prefetch':p.id};
  expect(capabilityProvider(s,'translation.prefetch')).toBeUndefined();
});
test('service groups follow the bound provider and all declarations merge by owner/page',()=>{
  const p=plugin(),other=plugin('author.replacement'),s=state();
  s.runtime!.states[other.id]='ready';s.runtime!.available={'translation.names':{plugin_id:other.id,generation:2}};
  expect(pluginSettingDestinations(s,p)).toEqual([]);
  expect(pluginSettingDestinations(s,other)).toEqual([{page:'translation',section:'plugin-settings:author.replacement:translation'}]);
  p.settings=[{id:'a',type:'text'},{id:'b',type:'text'}];p.ui.settings=[{id:'a',name:'A',fields:['a']},{id:'b',name:'B',fields:['b']}];
  expect(pluginSettingsSections(s,[p]).get(p.id)).toHaveLength(1);
  expect(pluginSettingDestinations(s,{...p,settings:[],ui:{}})).toEqual([]);
  s.runtime!.available={'builtin.channel':{plugin_id:p.id,generation:1}};
  expect(pluginSettingDestinations(s,{...p,settings:[],ui:{}})).toEqual([{page:'services',section:'service:builtin',provider:'builtin'}]);
});
test('passive removal stops saving, keeps the draft and rejects old generation replies',async()=>{
  window.matchMedia=vi.fn().mockReturnValue({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()});
  const p=plugin('author.draft-retention');p.settings=[{id:'token',type:'text',label:'Access token'}];
  const s=state(p.id),query=new QueryClient({defaultOptions:{queries:{retry:false}}}),saves=new SaveRegistry();
  query.setQueryData(['application'],s);query.setQueryData(['plugins'],[p]);
  let delayPatch=false, completeOld: ((value:any)=>void) | undefined;
  vi.mocked(subscribe).mockResolvedValue(()=>{});
  vi.mocked(call).mockImplementation(async(method,params:any)=>{
    if(method==='state.get') return s as never;
    if(method==='plugins.list') return [p] as never;
    if(method==='plugins.web_call') {
      if(params.method==='settings.get') return {values:{token:'saved'},options:{}} as never;
      if(params.method==='settings.patch') {
        if(delayPatch) {delayPatch=false;return new Promise(resolve=>{completeOld=resolve;}) as never;}
        return {values:params.params.fields,options:{}} as never;
      }
      if(params.method==='context.get') return {plugin_id:p.id,locale:'en_US',theme:'light',scope:{}} as never;
    }
    return [] as never;
  });
  function Harness(){usePluginModules();return <ModuleSettings page="application"/>;}
  render(<QueryClientProvider client={query}><UiProvider text={key=>key}><SettingsProvider>
    <ModuleSaveContext.Provider value={(id,handler)=>saves.register(id,handler)}><Harness/></ModuleSaveContext.Provider>
  </SettingsProvider></UiProvider></QueryClientProvider>);
  const input=await screen.findByRole('textbox',{name:'Access token'});
  await waitFor(()=>expect(input).toHaveProperty('value','saved'));
  fireEvent.change(input,{target:{value:'unsaved input'}});
  await act(async()=>{query.setQueryData(['application'],{...s,runtime:{...s.runtime,states:{[p.id]:'failed'}}});});
  await waitFor(()=>expect(screen.queryByRole('textbox')).toBeNull());
  await new Promise(resolve=>setTimeout(resolve,650));
  expect(vi.mocked(call).mock.calls.some(([method,params]:any)=>method==='plugins.web_call'&&params.method==='settings.patch')).toBe(false);
  await act(async()=>{query.setQueryData(['application'],{...s,runtime:{...s.runtime,contributions:{...s.runtime!.contributions,settings:[{...s.runtime!.contributions.settings![0],generation:2}]}}});});
  const restored=await screen.findByRole('textbox',{name:'Access token'});
  await waitFor(()=>expect(restored).toHaveProperty('value','unsaved input'));
  await act(async()=>{expect(await saves.flush()).toBe(true);});
  expect(vi.mocked(call).mock.calls.some(([method,params]:any)=>method==='plugins.web_call'&&params.method==='settings.patch'&&params.generation===2&&params.params.fields.token==='unsaved input')).toBe(true);
  delayPatch=true;
  fireEvent.change(restored,{target:{value:'draft during request'}});
  let oldFlush:Promise<boolean>;
  act(()=>{oldFlush=saves.flush();});
  await waitFor(()=>expect(completeOld).toBeTypeOf('function'));
  await act(async()=>{query.setQueryData(['application'],{...s,runtime:{...s.runtime,states:{[p.id]:'failed'}}});});
  await waitFor(()=>expect(screen.queryByRole('textbox')).toBeNull());
  await act(async()=>{query.setQueryData(['application'],{...s,runtime:{...s.runtime,contributions:{...s.runtime!.contributions,settings:[{...s.runtime!.contributions.settings![0],generation:3}]}}});});
  const newest=await screen.findByRole('textbox',{name:'Access token'});
  await waitFor(()=>expect(newest).toHaveProperty('value','draft during request'));
  await act(async()=>{expect(await saves.flush()).toBe(true);});
  await act(async()=>{completeOld!({values:{token:'obsolete response'},options:{}});await oldFlush!;});
  expect(newest).toHaveProperty('value','draft during request');
  expect(vi.mocked(call).mock.calls.some(([method,params]:any)=>method==='plugins.web_call'&&params.method==='settings.patch'&&params.generation===3)).toBe(true);
  query.clear();
});

test('same owner generation values refresh preserves input focus and font local state',async()=>{
  window.matchMedia=vi.fn().mockReturnValue({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()});
  Element.prototype.scrollIntoView=vi.fn();
  const p=plugin('author.refresh-preservation');
  p.settings=[{id:'token',type:'text',label:'Access token'}];
  p.ui.settings=[{id:'preferences',name:'Preferences',page:'translation',fields:['token']}];
  const s=state(p.id),query=new QueryClient({defaultOptions:{queries:{retry:false}}});
  Object.assign(s,{messages,translation_languages:['English','日本語']});
  Object.assign(s.settings,{target_lang:'English',font_adaptation:{enabled:false,overrides:{}}});
  s.runtime!.available={'fonts.adaptation':{plugin_id:p.id,generation:1}};
  query.setQueryData(['application'],s);query.setQueryData(['plugins'],[p]);
  vi.mocked(subscribe).mockResolvedValue(()=>{});
  vi.mocked(call).mockImplementation(async(method,params:any)=>{
    if(method==='state.get')return s as never;
    if(method==='plugins.list')return [p] as never;
    if(method==='plugins.web_call'){
      if(params.method==='settings.get')return {values:{token:'saved'},options:{}} as never;
      if(params.method==='context.get')return {plugin_id:p.id,locale:'en_US',theme:'light',scope:{}} as never;
    }
    if(method==='fonts.status')return [] as never;
    if(method==='fonts.catalog')return {id:params.target_lang==='日本語'?'ja':'en',presets:Object.fromEntries(['sans','serif','hand','heavy','pixel','fantasy'].map(category=>[category,{name:'Preset '+category,ready:false,missing_bytes:0,preview:'',assets:[]}]))} as never;
    return {} as never;
  });
  function Harness(){usePluginModules();return <ModuleSettings page="translation"/>;}
  render(<QueryClientProvider client={query}><UiProvider text={key=>key}><SettingsProvider><Harness/></SettingsProvider></UiProvider></QueryClientProvider>);
  const input=await screen.findByRole('textbox',{name:'Access token'});
  await waitFor(()=>expect(input).toHaveProperty('value','saved'));
  await screen.findByText('Preset sans');
  fireEvent.keyDown(screen.getByRole('combobox',{name:'Target language'}),{key:'ArrowDown'});
  fireEvent.click(await screen.findByRole('option',{name:'日本語'}));
  await waitFor(()=>expect(call).toHaveBeenCalledWith('fonts.catalog',{target_lang:'日本語'}));
  fireEvent.click(screen.getAllByRole('button',{name:'Choose local font'})[0]);
  expect(screen.getByTestId('open-font-picker')).toBeTruthy();
  input.focus();expect(document.activeElement).toBe(input);
  await act(async()=>{query.setQueryData(['plugins'],[{...p,values:{token:'newly saved'},description:'Refreshed metadata'}]);});
  await waitFor(()=>expect(screen.getByText('Refreshed metadata')).toBeTruthy());
  const actual={sameInput:screen.getByRole('textbox',{name:'Access token'})===input,
    focused:document.activeElement===input,
    language:screen.getByRole('combobox',{name:'Target language'}).textContent,
    pickerOpen:!!screen.queryByTestId('open-font-picker')};
  console.log('same-generation-refresh',JSON.stringify(actual));
  expect(actual).toEqual({sameInput:true,focused:true,language:'日本語',pickerOpen:true});
  const refreshed={...p,values:{token:'newly saved'},description:'Refreshed metadata'},other=plugin('author.other-refresh');
  await act(async()=>{query.setQueryData(['plugins'],[refreshed,other]);});
  await act(async()=>{query.setQueryData(['plugins'],[refreshed,{...other,description:'Another owner changed',values:{updated:true}}]);});
  expect(screen.getByRole('textbox',{name:'Access token'})).toBe(input);
  expect(document.activeElement).toBe(input);
  expect(screen.getByRole('combobox',{name:'Target language'}).textContent).toBe('日本語');
  expect(screen.getByTestId('open-font-picker')).toBeTruthy();
  fireEvent.change(input,{target:{value:'direct-generation-draft'}});
  await act(async()=>{query.setQueryData(['application'],{...s,runtime:{...s.runtime,
    available:{'fonts.adaptation':{plugin_id:p.id,generation:2}},
    contributions:{...s.runtime!.contributions,settings:[{...s.runtime!.contributions.settings![0],generation:2}]}}});});
  await waitFor(()=>expect(screen.getByRole('textbox',{name:'Access token'})).not.toBe(input));
  const replacement=screen.getByRole('textbox',{name:'Access token'});
  await waitFor(()=>expect(replacement).toHaveProperty('value','direct-generation-draft'));
  expect(screen.getByRole('combobox',{name:'Target language'}).textContent).toBe('English');
  expect(screen.queryByTestId('open-font-picker')).toBeNull();
  query.clear();
});
