"""Small bidirectional JSON RPC transport, independent of Qt and stdio."""

from __future__ import annotations

import itertools
import json
import socket
import struct
import threading
import time
import contextvars
from concurrent.futures import ThreadPoolExecutor
from collections import deque

from renpylens_sdk import PluginCancelled, PluginError
from renpylens_sdk.contracts import MAX_FRAME, ServiceError

request_cancelled = contextvars.ContextVar('rpc_request_cancelled', default=None)
request_progress = contextvars.ContextVar('rpc_request_progress', default=None)


def _read_exact(sock, count):
    chunks = bytearray()
    while len(chunks) < count:
        data = sock.recv(count - len(chunks))
        if not data:
            raise EOFError("Plugin connection closed")
        chunks.extend(data)
    return bytes(chunks)


def receive(sock):
    size, = struct.unpack("!I", _read_exact(sock, 4))
    if size > MAX_FRAME:
        raise PluginError("Plugin message exceeds the batch size limit")
    return json.loads(_read_exact(sock, size).decode("utf-8"))


def send(sock, value):
    data = json.dumps(value, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_FRAME:
        raise PluginError("Plugin message exceeds the batch size limit")
    sock.sendall(struct.pack("!I", len(data)) + data)


class RpcPeer:
    def __init__(self, sock, handler, on_cancel=None, on_event=None, describe_error=None, *, slow_methods=()):
        self.sock = sock
        self.handler = handler
        self.on_cancel = on_cancel
        self.on_event = on_event
        self.describe_error = describe_error
        self._executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rpc-call")
        self._capacity = threading.BoundedSemaphore(64)
        self._slow_methods = frozenset(slow_methods)
        self._slow_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix='rpc-work') if slow_methods else None
        self._slow_capacity = threading.BoundedSemaphore(32)
        self._send_lock = threading.Lock()
        self._lock = threading.Lock()
        self._pending = {}
        self._incoming = {}
        self._ids = itertools.count(1)
        self.closed = threading.Event()
        self.reader = threading.Thread(target=self._read, daemon=True, name="plugin-rpc")
        self.reader.start()

    def _send(self, value, before_send=None):
        with self._send_lock:
            if before_send is not None:
                before_send()
            send(self.sock, value)

    def notify_cancel(self, request_id=None):
        try:
            self._send({"kind": "cancel", "id": request_id})
        except OSError:
            pass

    def notify(self, method, params=None):
        self._send({"kind":"event", "method":method, "params":params or {}})

    def call(self, method, params=None, timeout=None, cancel=None, on_progress=None, *, before_send=None):
        if cancel is not None and cancel.is_set():raise PluginCancelled('Plugin task cancelled')
        request_id = next(self._ids)
        pending = {"event": threading.Event(), "progress": deque()}
        with self._lock:
            if self.closed.is_set():
                raise PluginError("Plugin connection closed")
            self._pending[request_id] = pending
        try:
            self._send({"kind": "request", "id": request_id, "method": method, "params": params or {}}, before_send)
            deadline = None if timeout is None else time.monotonic() + timeout
            interrupted = None
            callback_error = None
            grace = None
            while True:
                pending["event"].wait(0.02)
                with self._lock:
                    updates = list(pending['progress']); pending['progress'].clear()
                    completed = 'result' in pending or 'error' in pending
                    if not completed: pending['event'].clear()
                for update in updates:
                    if on_progress and interrupted is None:
                        try:
                            on_progress(update)
                        except Exception as error:
                            callback_error = error
                            interrupted = 'CALLBACK_FAILED'
                            self.notify_cancel(request_id)
                            grace = time.monotonic() + 2
                now = time.monotonic()
                if interrupted is None and ((cancel is not None and cancel.is_set()) or
                                             (deadline is not None and now >= deadline)):
                    interrupted = 'CANCELLED' if cancel is not None and cancel.is_set() else 'TIMEOUT'
                    self.notify_cancel(request_id)
                    grace = now + 2
                if completed: break
                if grace is not None and now >= grace:
                    self.close()
                    if callback_error is not None: raise callback_error
                    raise TimeoutError('Plugin did not acknowledge request cancellation')
            if callback_error is not None: raise callback_error
            if interrupted == 'CANCELLED': raise PluginCancelled('Plugin task cancelled')
            if interrupted == 'TIMEOUT': raise ServiceError('TIMEOUT', 'Plugin request timed out')
            if "error" in pending:
                error = pending['error']
                if isinstance(error, dict):
                    raise ServiceError(error['code'], error['message'], error.get('details'))
                raise PluginError(error)
            return pending.get("result")
        finally:
            with self._lock:
                self._pending.pop(request_id, None)

    def _dispatch(self, message, cancelled, capacity=None):
        reply = {"kind": "response", "id": message["id"]}
        token = request_cancelled.set(cancelled)
        progress_token = request_progress.set(lambda value:self._send({'kind':'progress','id':message['id'],'value':value}))
        try:
            if cancelled.is_set():
                raise PluginCancelled('Plugin task cancelled')
            reply["result"] = self.handler(message["method"], message.get("params", {}))
        except Exception as exc:
            reply["error"] = self.describe_error(exc) if self.describe_error else (
                exc.to_dict() if isinstance(exc, ServiceError) else
                {'code':'CANCELLED' if isinstance(exc, PluginCancelled) else 'PLUGIN_ERROR',
                 'message':f'{type(exc).__name__}: {exc}', 'details':None})
        try:
            self._send(reply)
        except (OSError, ValueError, TypeError, PluginError) as exc:
            # Serialization errors must wake the caller rather than leave it waiting.
            if not self.closed.is_set():
                try:
                    self._send({"kind": "response", "id": message["id"], "error": str(exc)})
                except OSError:
                    self.close()
        finally:
            request_cancelled.reset(token)
            request_progress.reset(progress_token)
            with self._lock:
                self._incoming.pop(message['id'], None)
            (capacity or self._capacity).release()

    def _read(self):
        try:
            while not self.closed.is_set():
                message = receive(self.sock)
                if message["kind"] == "cancel":
                    with self._lock:
                        for key, cancelled in self._incoming.items():
                            if message.get('id') is None or key == message['id']:
                                cancelled.set()
                    if self.on_cancel and message.get('id') is None:
                        self.on_cancel()
                elif message["kind"] == "request":
                    slow = message['method'] in self._slow_methods
                    capacity = self._slow_capacity if slow else self._capacity
                    executor = self._slow_executor if slow else self._executor
                    if capacity.acquire(blocking=False):
                        cancelled = threading.Event()
                        with self._lock:
                            if self.closed.is_set():
                                capacity.release()
                                return
                            self._incoming[message['id']] = cancelled
                            executor.submit(self._dispatch, message, cancelled, capacity)
                    else:
                        self._send({"kind":"response","id":message["id"],"error":"Request queue is full"})
                elif message["kind"] == "event" and self.on_event:
                    self.on_event(message["method"],message.get("params",{}))
                elif message["kind"] == "response":
                    with self._lock:
                        pending = self._pending.get(message["id"])
                        if pending is not None:
                            pending.update(message)
                            pending["event"].set()
                elif message['kind'] == 'progress':
                    with self._lock:
                        pending = self._pending.get(message['id'])
                        if pending is not None:
                            pending['progress'].append(message['value'])
                            pending['event'].set()
        except (OSError, EOFError, ValueError, KeyError, TypeError, PluginError):
            pass
        finally:
            self.close()

    def close(self):
        with self._lock:
            self.closed.set()
            for cancelled in self._incoming.values():
                cancelled.set()
            for pending in self._pending.values():
                if 'result' not in pending and 'error' not in pending:
                    pending["error"] = "Plugin connection closed"
                pending["event"].set()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
        self._executor.shutdown(wait=False, cancel_futures=True)
        if self._slow_executor:
            self._slow_executor.shutdown(wait=False, cancel_futures=True)
