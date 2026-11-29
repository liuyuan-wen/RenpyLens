// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AliasNote } from "./AliasNote";
import { call } from "../api";

vi.mock("../api", () => ({ call: vi.fn() }));
vi.mock("../state", () => ({ useText: () => (key: string, params: Record<string,string> = {}) => {
  let value=key === 'characters.alias_line' ? 'Alias {source}, translated as {translation}' : key;
  for(const [k,v] of Object.entries(params))value=value.replaceAll(`{${k}}`,v);
  return value;
} }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });
function setup() {
  const writers=new Map<symbol,()=>Promise<boolean>>();
  const dirty=vi.fn(), saved=vi.fn(async()=>{});
  const props={game:'g',character:'a',alias:{source:'Ari',translation:'阿里'},revision:'r1',writers,onDirty:dirty,onSaved:saved,disabled:false};
  const view=render(<AliasNote {...props}/>);
  return {...view,props,writers,dirty,saved,input:screen.getByRole('textbox')};
}
test('alias edits wait for blur and confirmation, keeping automatic storage fields separate', async()=>{
  const {input}=setup();
  fireEvent.change(input,{target:{value:'Alias Ari, translated as 阿黎'}});
  await new Promise(resolve=>setTimeout(resolve,650));
  expect(call).not.toHaveBeenCalled();
  fireEvent.blur(input);
  expect(screen.getByLabelText('characters.alias_translation')).toHaveProperty('value','阿黎');
  fireEvent.click(screen.getByRole('button',{name:'characters.alias_confirm'}));
  await waitFor(()=>expect(call).toHaveBeenCalledWith('characters.update',expect.objectContaining({aliases:[{source:'Ari',translation:'阿黎'}],expected_revision:'r1'})));
  const payload=vi.mocked(call).mock.calls[0][1];
  expect(payload).not.toHaveProperty('manual_notes');expect(payload).not.toHaveProperty('auto_notes');
});
test('window flush waits for a decision and revert makes no write',async()=>{
  const {input,writers}=setup();fireEvent.change(input,{target:{value:'free text'}});
  let result:Promise<boolean>;
  act(()=>{result=[...writers.values()][0]();});
  expect(screen.getByLabelText('characters.alias_source')).toHaveProperty('value','');
  fireEvent.click(screen.getByRole('button',{name:'characters.alias_revert'}));
  expect(await result!).toBe(true);expect(call).not.toHaveBeenCalled();
});
test('delete is explicit and errors preserve the draft across refresh',async()=>{
  const {input,rerender,props}=setup();
  vi.mocked(call).mockRejectedValueOnce(new Error('EDIT_CONFLICT'));
  fireEvent.change(input,{target:{value:''}});fireEvent.blur(input);
  fireEvent.click(screen.getByRole('button',{name:'characters.alias_confirm_delete'}));
  await screen.findByRole('alert');
  rerender(<AliasNote {...props} revision='r2'/>);
  expect(input).toHaveProperty('value','');
  fireEvent.click(screen.getByRole('button',{name:'characters.alias_confirm_delete'}));
  await waitFor(()=>expect(call).toHaveBeenLastCalledWith('characters.update',expect.objectContaining({removed_aliases:['Ari'],aliases:[],expected_revision:'r2'})));
});

test('unrelated note saves rebase the revision but external alias changes keep the conflict boundary',async()=>{
  const {input,rerender,props}=setup();
  fireEvent.change(input,{target:{value:'Alias Ari, translated as 阿黎'}});
  rerender(<AliasNote {...props} revision='r2'/>);
  fireEvent.blur(input);
  fireEvent.click(screen.getByRole('button',{name:'characters.alias_confirm'}));
  await waitFor(()=>expect(call).toHaveBeenLastCalledWith('characters.update',expect.objectContaining({expected_revision:'r2'})));
  cleanup();vi.mocked(call).mockReset();
  const next=setup();
  fireEvent.change(next.input,{target:{value:'Alias Ari, translated as 阿黎'}});
  next.rerender(<AliasNote {...next.props} alias={{source:'Ari',translation:'外部译名'}} revision='r2'/>);
  vi.mocked(call).mockRejectedValueOnce(new Error('EDIT_CONFLICT'));
  fireEvent.blur(next.input);
  fireEvent.click(screen.getByRole('button',{name:'characters.alias_confirm'}));
  await screen.findByRole('alert');
  expect(call).toHaveBeenLastCalledWith('characters.update',expect.objectContaining({expected_revision:'r1'}));
  expect(next.input).toHaveProperty('value','Alias Ari, translated as 阿黎');
});
