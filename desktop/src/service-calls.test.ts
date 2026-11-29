import {expect, test, vi} from 'vitest';
import {createHost} from '@renpylens/web-sdk';

function transport() {
  let id = 0;
  const listeners = new Set<(event: any) => void>();
  const running = new Map<string, {resolve: (value: any) => void; reject: (error: any) => void}>();
  const invoke = vi.fn(async (method: string, params: any) => {
    if (method === 'services.open') return {request_id: String(++id)};
    if (method === 'services.cancel') {
      running.get(params.request_id)?.reject({code:'CANCELLED',message:'cancelled',details:null});
      return null;
    }
    if (method === 'services.call') return new Promise((resolve,reject) => running.set(params.request_id,{resolve,reject}));
  });
  const off = vi.fn();
  const host = createHost(invoke, async (_name, callback) => {
    listeners.add(callback);
    return () => {listeners.delete(callback);off();};
  });
  return {host,invoke,running,off, progress:(request_id:string,value:any) => listeners.forEach(callback => callback({payload:{request_id,value}}))};
}

test('service progress and abort belong to one concurrent call and callbacks stay outside JSON', async () => {
  const rpc = transport(), abort = new AbortController(), seen:unknown[]=[];
  const service = rpc.host.services.require('settings');
  const first = service.call('settings.get',{}, {signal:abort.signal,onProgress:value=>seen.push(value)});
  const failure = expect(first).rejects.toMatchObject({code:'CANCELLED'});
  const second = service.call('settings.get',{});
  await vi.waitFor(() => expect(rpc.running.size).toBe(2));
  rpc.progress('2', {wrong:true});rpc.progress('1', {done:1});
  expect(seen).toEqual([{done:1}]);
  abort.abort();
  rpc.running.get('2')!.resolve({values:{},revision:1});
  await failure;
  await expect(second).resolves.toEqual({values:{},revision:1});
  for (const [method,params] of rpc.invoke.mock.calls) {
    if (method === 'services.call') {
      expect(params).not.toHaveProperty('signal');expect(params).not.toHaveProperty('onProgress');
    }
  }
  expect(rpc.off).toHaveBeenCalledTimes(2);
});

test('aborting during request setup releases the reserved request', async () => {
  const rpc=transport(),abort=new AbortController();
  const call=rpc.host.services.require('settings').call('settings.get',{}, {signal:abort.signal});
  abort.abort();
  await expect(call).rejects.toMatchObject({code:'CANCELLED'});
  expect(rpc.invoke).toHaveBeenCalledWith('services.cancel',{request_id:'1'});
  expect(rpc.running.size).toBe(0);
});

test('a throwing progress callback cancels its call and releases the listener', async () => {
  const rpc=transport();
  const call=rpc.host.services.require('settings').call('settings.get',{}, {onProgress:()=>{throw new Error('callback failed');}});
  const failure=expect(call).rejects.toThrow('callback failed');
  await vi.waitFor(()=>expect(rpc.running.size).toBe(1));
  rpc.progress('1',{});
  await failure;expect(rpc.off).toHaveBeenCalledOnce();
});

test('development save preparation acknowledges success, veto and failure with the matching request ID', async () => {
  for (const outcome of ['saved', 'veto', 'failure']) {
    let listener: ((event: any) => unknown) | undefined;
    const invoke = vi.fn(async () => null), off = vi.fn();
    const host = createHost(invoke, async (name, callback) => {
      expect(name).toBe('plugin-save-requested'); listener = callback; return off;
    });
    const release = await host.onPrepare(async () => {
      if (outcome === 'failure') throw new Error('save failed');
      return outcome === 'saved';
    });
    const prepared = listener!({ payload: { request_id: outcome } });
    if (outcome === 'failure') await expect(prepared).rejects.toThrow('save failed');
    else await prepared;
    expect(invoke).toHaveBeenCalledWith('ui.save_result', { request_id: outcome, saved: outcome === 'saved' });
    release(); expect(off).toHaveBeenCalledOnce();
  }
});
