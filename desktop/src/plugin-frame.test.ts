// @vitest-environment jsdom
import { afterEach, expect, test, vi } from 'vitest';
import { attachFrame, frameTransport } from '@renpylens/web-sdk/frame';

class Port {
  onmessage: ((event: { data: Record<string, unknown> }) => unknown) | null = null;
  start = vi.fn(); close = vi.fn(); postMessage = vi.fn();
  receive(data: Record<string, unknown>) { return this.onmessage?.({ data }); }
}
const channels: Array<{port1: Port;port2: Port}> = [];
function channelMock() {
  vi.stubGlobal('MessageChannel', class {
    port1 = new Port(); port2 = new Port();
    constructor() { channels.push(this); }
  });
}
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); channels.length = 0; document.body.innerHTML = ''; });
function fixture() {
  channelMock();
  const frame = document.createElement('iframe'); document.body.append(frame);
  const invoke = vi.fn(async () => 'ok');
  let save: (() => Promise<boolean>) | null = null;
  const send = vi.spyOn(frame.contentWindow!, 'postMessage').mockImplementation(() => {});
  const dispose = attachFrame(frame, {invoke,subscribe:() => () => {},registerSave:(value) => {save = value;},close:vi.fn()});
  const connect = () => window.dispatchEvent(new MessageEvent('message',{source:frame.contentWindow,data:{type:'renpylens:connect'}}));
  return {frame,invoke,send,dispose,connect,save:() => save!()};
}
test('iframe identity comes from its exact window, and stale ports cannot call the host',async () => {
  const f = fixture();
  window.dispatchEvent(new MessageEvent('message',{source:window,data:{type:'renpylens:connect'}}));
  expect(f.send).not.toHaveBeenCalled();
  f.connect(); const old = channels[0].port1;
  await old.receive({kind:'request',id:1,method:'context.get',params:{plugin_id:'forged'}});
  expect(f.invoke).toHaveBeenCalledTimes(1);
  f.connect();
  await old.receive({kind:'request',id:2,method:'texts.query',params:{}});
  expect(f.invoke).toHaveBeenCalledTimes(1);
  expect(old.close).toHaveBeenCalled();
  f.dispose();
});
test('reload discards an earlier response and resolves a pending save as unsuccessful',async () => {
  const f = fixture(); f.connect(); const old = channels[0].port1;
  let resolve!: (value: string) => void;
  f.invoke.mockImplementationOnce(() => new Promise((done) => { resolve = done; }));
  const request = old.receive({kind:'request',id:1,method:'services.call',params:{}});
  await old.receive({kind:'request',id:2,method:'ui.guard_close',params:{enabled:true}});
  const save = f.save(); f.connect(); expect(await save).toBe(false);
  resolve('late'); await request;
  expect(old.postMessage.mock.calls.some(([message]) => message.id === 1)).toBe(false);
  f.dispose();
});
test('save interception awaits the page response and disposal revokes it',async () => {
  const f = fixture(); f.connect(); const port = channels[0].port1;
  await port.receive({kind:'request',id:1,method:'ui.guard_close',params:{enabled:true}});
  const save = f.save(); const message = port.postMessage.mock.calls.at(-1)![0];
  await port.receive({kind:'response',id:message.id,result:true}); expect(await save).toBe(true);
  const pending = f.save(); f.dispose(); expect(await pending).toBe(false);
});
test('disconnect rejects current and future SDK requests',async () => {
  vi.spyOn(window.parent,'postMessage').mockImplementation(() => {});
  const transport = frameTransport(), port = new Port();
  window.dispatchEvent(new MessageEvent('message',{source:window.parent,data:{type:'renpylens:connected'},ports:[port as unknown as MessagePort]}));
  const pending = transport.invoke('context.get');
  const rejected = expect(pending).rejects.toThrow('expired');
  await Promise.resolve(); await port.receive({kind:'disconnect',error:'expired'});
  await rejected; await expect(transport.invoke('context.get')).rejects.toThrow('expired');
  transport.dispose();
});
