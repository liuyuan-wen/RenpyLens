/** Isolated iframe transport. The host binds the frame's identity and lifetime. */
import { ServiceError } from './errors.js';
export function frameTransport() {
  let next = 0, port, stopped, connectResolve, connectReject;
  const pending = new Map(), listeners = new Map();
  const connected = new Promise((resolve, reject) => { connectResolve = resolve; connectReject = reject; });
  const dispose = (reason = 'Plugin page disconnected') => {
    if (stopped) return;
    stopped = new Error(reason);
    clearTimeout(connectTimer);
    window.removeEventListener('message', receive);
    window.removeEventListener('pagehide', onPageHide);
    window.removeEventListener('load', connect);
    connectReject(stopped);
    for (const entry of pending.values()) { clearTimeout(entry.timer); entry.reject(stopped); }
    pending.clear(); listeners.clear(); port?.close();
  };
  const onPageHide = () => dispose();
  const receive = (event) => {
    if (stopped || event.source !== window.parent || event.data?.type !== 'renpylens:connected' || !event.ports[0]) return;
    window.removeEventListener('message', receive); clearTimeout(connectTimer);
    port = event.ports[0];
    port.onmessage = async ({ data }) => {
      if (stopped) return;
      if (data.kind === 'disconnect') { dispose(data.error); return; }
      if (data.kind === 'event') {
        const handlers = [...(listeners.get(data.name) ?? [])];
        try {
          const results = await Promise.all(handlers.map((handler) => handler({ payload: data.payload })));
          if (!stopped && data.id) port.postMessage({ kind: 'response', id: data.id, result: results.every((v) => v !== false) });
        } catch { if (!stopped && data.id) port.postMessage({ kind: 'response', id: data.id, result: false }); }
        return;
      }
      const entry = pending.get(data.id);
      if (!entry) return;
      pending.delete(data.id); clearTimeout(entry.timer);
      data.error ? entry.reject(new ServiceError(data.error)) : entry.resolve(data.result);
    };
    port.onmessageerror = () => dispose('Invalid plugin page message');
    port.start(); connectResolve();
  };
  const connectTimer = setTimeout(() => dispose('Plugin page connection timed out'), 15000);
  window.addEventListener('message', receive);
  window.addEventListener('pagehide', onPageHide);
  const connect = () => window.parent.postMessage({ type: 'renpylens:connect' }, '*');
  if (document.readyState === 'complete') connect();
  else window.addEventListener('load', connect, { once: true });
  // The consumer may load the SDK before making its first call.
  connected.catch(() => {});
  return {
    dispose,
    async invoke(method, params = {}) {
      await connected;
      if (stopped) throw stopped;
      return new Promise((resolve, reject) => {
        const id = ++next;
        const timer = setTimeout(() => { pending.delete(id); reject(new Error('Plugin page request timed out')); }, 120000);
        pending.set(id, { resolve, reject, timer });
        port.postMessage({ kind: 'request', id, method, params });
      });
    },
    async listen(name, callback) {
      await connected;
      if (stopped) throw stopped;
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(callback);
      return () => listeners.get(name)?.delete(callback);
    },
  };
}

export function attachFrame(frame, { invoke, subscribe, registerSave, close }) {
  let disposed = false, port, guarded = false, sequence = 0, epoch = 0;
  const pending = new Map();
  const disconnect = () => {
    ++epoch; guarded = false;
    for (const { resolve, timer } of pending.values()) { clearTimeout(timer); resolve(false); }
    pending.clear();
    port?.postMessage({ kind: 'disconnect', error: 'Plugin page instance expired' });
    port?.close(); port = undefined;
  };
  const receive = (event) => {
    if (disposed || event.source !== frame.contentWindow || event.data?.type !== 'renpylens:connect') return;
    disconnect();
    const channel = new MessageChannel(), current = channel.port1, generation = epoch;
    port = current;
    current.onmessage = async ({ data }) => {
      if (disposed || generation !== epoch) return;
      if (data.kind === 'response') {
        const entry = pending.get(data.id);
        if (entry) { clearTimeout(entry.timer); entry.resolve(data.result === true); pending.delete(data.id); }
        return;
      }
      if (data.kind !== 'request' || !Number.isSafeInteger(data.id) || typeof data.method !== 'string') return;
      try {
        let result;
        if (data.method === 'ui.guard_close') { guarded = data.params?.enabled === true; result = null; }
        else if (data.method === 'ui.close') { if (!pending.size) close(); result = null; }
        else result = await invoke(data.method, data.params ?? {});
        if (!disposed && generation === epoch) current.postMessage({ kind: 'response', id: data.id, result });
      } catch (error) {
        if (!disposed && generation === epoch) current.postMessage({ kind: 'response', id: data.id, error: new ServiceError(error).toJSON() });
      }
    };
    current.start();
    frame.contentWindow.postMessage({ type: 'renpylens:connected' }, '*', [channel.port2]);
  };
  window.addEventListener('message', receive);
  frame.addEventListener('load', disconnect);
  registerSave(async () => {
    if (!guarded || !port) return true;
    return new Promise((resolve) => {
      const id = `close:${++sequence}`;
      const timer = setTimeout(() => { pending.delete(id); resolve(false); }, 15000);
      pending.set(id, { resolve, timer });
      port.postMessage({ kind: 'event', name: 'plugin-close-requested', id, payload: {} });
    });
  });
  const off = subscribe((name, payload) => port?.postMessage({ kind: 'event', name, payload }));
  return () => {
    disposed = true; disconnect();
    window.removeEventListener('message', receive); frame.removeEventListener('load', disconnect);
    off(); registerSave(null);
  };
}
