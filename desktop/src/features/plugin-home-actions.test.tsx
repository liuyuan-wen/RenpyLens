// @vitest-environment jsdom
import {afterEach, expect, test, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {PluginHomeActions} from './plugin-home-actions';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import renpyManifest from '../../../plugins/renpylens-tools.renpy/plugin.json';
import rpgmManifest from '../../../plugins/renpylens-tools.rpgmaker/plugin.json';
import messages from '../../../assets/locales/zh_CN.json';
const query=new QueryClient({defaultOptions:{queries:{retry:false}}});
const view=()=> <QueryClientProvider client={query}><PluginHomeActions/></QueryClientProvider>;
const fixture = vi.hoisted(() => ({game:undefined as {cache_id:string}|undefined,actions:[] as object[],flush:vi.fn(),open:vi.fn(),plugins:[] as object[]}));
vi.mock('../state', () => ({useApplication:() => ({data:{game:fixture.game,settings:{target_lang:'English'},runtime:{contributions:{actions:fixture.actions}}}}),
  useText:()=> (key:string,params:Record<string,string>={})=>Object.entries(params).reduce((text,[key,value])=>text.replaceAll(`{${key}}`,value),(messages as Record<string,string>)[key]??key),useSettings:() => ({flush:fixture.flush})}));
vi.mock('../api', () => ({native:{pluginWindow:fixture.open}}));
vi.mock('./plugin-navigation', () => ({usePlugins:() => ({data:fixture.plugins})}));
afterEach(() => {cleanup();query.clear();vi.resetAllMocks();fixture.game=undefined;fixture.actions=[];fixture.plugins=[];});
test('no built in tool button appears without a running contribution', () => {
  render(view());expect(screen.queryByRole('button')).toBeNull();
});
test('any plugin can contribute a localized window and settings save runs first', async () => {
  fixture.actions=[{id:'plugin:author.any:test',plugin_id:'author.any',placement:'home',generation:2,name:'Tools',window_id:'settings'}];
  fixture.plugins=[{id:'author.any',commands:[],ui:{home_actions:[{id:'test',window:'settings',name:'本地工具'}]}}];
  fixture.flush.mockResolvedValue(true);
  const {rerender}=render(view());
  fireEvent.click(screen.getByRole('button',{name:'本地工具'}));
  await waitFor(() => expect(fixture.open).toHaveBeenCalledWith('author.any','settings',{target_lang:'English',game_id:undefined,sources:undefined}));
  expect(fixture.flush.mock.invocationCallOrder[0]).toBeLessThan(fixture.open.mock.invocationCallOrder[0]);
  fixture.actions=[];rerender(view());expect(screen.queryByRole('button')).toBeNull();
});
test('a failed settings save prevents opening the window', async () => {
  fixture.actions=[{id:'test',plugin_id:'author.any',placement:'home',generation:2,name:'Tools',window_id:'settings'}];
  fixture.plugins=[{id:'author.any',commands:[],ui:{}}];
  fixture.flush.mockResolvedValue(false);render(view());
  fireEvent.click(screen.getByRole('button',{name:'Tools'}));
  await waitFor(() => expect(fixture.flush).toHaveBeenCalled());expect(fixture.open).not.toHaveBeenCalled();
});

test('tool buttons show each game switch and update after settings changes or game selection', async () => {
  const plugins=[renpyManifest,rpgmManifest].map(manifest=>({...manifest,enabled:true,commands:[],values:{games:{
    first:{enabled:manifest===renpyManifest},second:{enabled:manifest===rpgmManifest}
  }},ui:{...manifest.ui,home_actions:manifest.ui.home_actions.map(action=>({...action,name:manifest.locales.zh_CN['ui.home_actions.tools.name']}))}}));
  fixture.plugins=plugins;
  fixture.actions=plugins.map(plugin=>({id:`plugin:${plugin.id}:tools`,plugin_id:plugin.id,placement:'home',generation:1,name:plugin.name,window_id:'settings'}));
  fixture.game={cache_id:'first'};fixture.flush.mockResolvedValue(true);
  const page=render(view());
  expect(screen.getByRole('button',{name:'Ren’Py 工具：开'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'RPGM工具：关'})).toBeTruthy();
  plugins[0].values.games.first.enabled=false;page.rerender(view());
  fireEvent.click(screen.getByRole('button',{name:'Ren’Py 工具：关'}));
  await waitFor(()=>expect(fixture.open).toHaveBeenCalledWith(renpyManifest.id,'settings',{game_id:'first',target_lang:'English',sources:undefined}));
  fixture.game={cache_id:'second'};page.rerender(view());
  expect(screen.getByRole('button',{name:'Ren’Py 工具：关'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'RPGM工具：开'})).toBeTruthy();
  fixture.game={cache_id:'new-game'};page.rerender(view());
  expect(screen.getByRole('button',{name:'RPGM工具：关'})).toBeTruthy();
  fixture.game=undefined;page.rerender(view());
  expect(screen.getByRole('button',{name:'Ren’Py 工具：关'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'RPGM工具：关'})).toBeTruthy();
});

test('any action can display its own boolean game setting without changing its window action', () => {
  fixture.game={cache_id:'game'};
  fixture.actions=[{id:'plugin:author.any:test',plugin_id:'author.any',placement:'home',generation:2,name:'Tools',window_id:'settings'}];
  fixture.plugins=[{id:'author.any',commands:[],values:{games:{game:{visible:true}}},ui:{actions:[
    {id:'test',window:'settings',name:'本地工具',placement:'home',state:{game_setting:'visible'}}
  ]}}];
  const page=render(view());expect(screen.getByRole('button',{name:'本地工具：开'})).toBeTruthy();
  fixture.actions=[];page.rerender(view());expect(screen.queryByRole('button')).toBeNull();
});
