"""Bounded loopback transport, independent of the development server."""
import json
import os
from pathlib import Path
import secrets
import socket
import struct
import threading
import time
from renpylens_sdk.contracts import ServiceError
from core import logging as journal
from plugin_runtime.diagnostics import diagnostics
from plugin_runtime.private_descriptor import (
    _descriptor_lock, remove_owned_descriptor, write_private_descriptor,
)

PROTOCOL = 1
REQUEST_LIMIT = 64 * 1024
RESPONSE_LIMIT = 256 * 1024
ERROR_MESSAGES = {
    'AGENT_UNAVAILABLE': 'External AI access is unavailable',
    'AUTHENTICATION': 'Authentication failed',
    'PROTOCOL_MISMATCH': 'Unsupported protocol version',
    'PERMISSION_DENIED': 'Permission required in Settings',
    'UNKNOWN_TOOL': 'Unknown tool', 'INVALID_ARGUMENT': 'Invalid arguments',
    'GAME_NOT_FOUND': 'Game not found', 'STALE_SESSION': 'Session has changed',
    'STALE_CURSOR': 'Cursor is no longer valid',
    'BRIDGE_INSTALL_REQUIRED': 'Manual game component installation required',
    'PROVIDER_UNAVAILABLE': 'Provider unavailable', 'BUSY': 'Agent is busy',
    'TIMEOUT': 'Request timed out', 'CANCELLED': 'Request cancelled',
    'DRAFT_CONFLICT': 'Entry has a pending draft',
    'MANUAL_PROTECTED': 'Manual translation is protected',
    'VERSION_CONFLICT': 'Entry version has changed',
    'STALE_SCOPE': 'Workbench scope has changed',
    'PREVIEW_EXPIRED': 'Preview has expired',
    'PREVIEW_NOT_FOUND': 'Preview not found',
    'INVALID_TRANSLATION': 'Invalid translation',
    'SHARED_NAME_PROTECTED': 'Shared name is protected',
}


def describe_error(error):
    code = getattr(error, 'code', None)
    if code not in ERROR_MESSAGES:
        code = 'AGENT_UNAVAILABLE'
    return {'code': code, 'message': ERROR_MESSAGES[code]}


def _exact(connection, count, deadline=None):
    data = bytearray()
    while len(data) < count:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise socket.timeout()
            connection.settimeout(remaining)
        chunk = connection.recv(count - len(data))
        if not chunk:
            raise EOFError()
        data.extend(chunk)
    return data


def receive(connection, *, deadline=None):
    size, = struct.unpack('!I', _exact(connection, 4, deadline))
    if size > REQUEST_LIMIT:
        raise ServiceError('INVALID_ARGUMENT', 'Frame too large')
    try:
        return json.loads(_exact(connection, size, deadline).decode('utf-8'),
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, UnicodeError):
        raise ServiceError('INVALID_ARGUMENT', 'Invalid JSON') from None


def send(connection, value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(data) > RESPONSE_LIMIT:
        raise ServiceError('INVALID_ARGUMENT', 'Response too large')
    connection.sendall(struct.pack('!I', len(data)) + data)


class AgentServer:
    def __init__(self, directory, host_version, dispatch, generation):
        self.path = Path(directory) / 'agent-bridge.json'
        self.dispatch, self.generation = dispatch, generation
        self.closed = threading.Event()
        self.lock = threading.RLock()
        self.peers, self.workers = set(), set()
        self.token = secrets.token_urlsafe(32)
        journal.register_secrets({'token': self.token})
        diagnostics.register_secrets({'token': self.token})
        self.instance_id = secrets.token_urlsafe(24)
        self.listener = socket.socket()
        try:
            self.listener.bind(('127.0.0.1', 0))
            self.listener.listen(8)
            self.listener.settimeout(.2)
            self.descriptor = dict(protocol=1, transport='tcp', port=self.listener.getsockname()[1],
                                   pid=os.getpid(), instance_id=self.instance_id,
                                   host_version=host_version, token=self.token)
            write_private_descriptor(
                self.path, self.descriptor, busy_message='Profile already has an active Agent',
            )
            self.thread = threading.Thread(target=self._accept, name='agent-listener', daemon=True)
            self.thread.start()
        except BaseException:
            self.listener.close()
            remove_owned_descriptor(self.path, self.instance_id)
            raise

    def _accept(self):
        while not self.closed.is_set():
            try:
                connection, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self.lock:
                if self.closed.is_set() or len(self.peers) >= 8:
                    connection.close()
                    continue
                self.peers.add(connection)
                worker = threading.Thread(target=self._connection, args=(connection,), name='agent-client', daemon=True)
                self.workers.add(worker)
                worker.start()

    def _connection(self, connection):
        request_id = None
        try:
            connection.settimeout(5)
            hello = receive(connection, deadline=time.monotonic() + 5)
            if not isinstance(hello, dict) or set(hello) != {'protocol', 'token'}:
                raise ServiceError('AUTHENTICATION', '')
            if type(hello['protocol']) is not int or hello['protocol'] != PROTOCOL:
                raise ServiceError('PROTOCOL_MISMATCH', '')
            if (not isinstance(hello['token'], str) or not hello['token'].isascii() or
                    not secrets.compare_digest(hello['token'], self.token) or self.closed.is_set()):
                raise ServiceError('AUTHENTICATION', '')
            send(connection, {'protocol': PROTOCOL, 'instance_id': self.instance_id})
            connection.settimeout(35)
            while not self.closed.is_set():
                request = receive(connection)
                if (not isinstance(request, dict) or set(request) != {'id', 'tool', 'params'} or
                        type(request['id']) not in (str, int) or
                        isinstance(request['id'], str) and len(request['id']) > 128 or
                        type(request['id']) is int and abs(request['id']) > 9007199254740991 or
                        not isinstance(request['tool'], str)):
                    raise ServiceError('INVALID_ARGUMENT', '')
                request_id = request['id']
                try:
                    result = self.dispatch(request['tool'], request['params'], self.generation)
                    send(connection, {'id': request_id, 'result': result})
                except Exception as error:
                    send(connection, {'id': request_id, 'error': describe_error(error)})
        except (EOFError, OSError):
            pass
        except Exception as error:
            try:
                send(connection, {'id': request_id, 'error': describe_error(error)})
            except OSError:
                pass
        finally:
            with self.lock:
                self.peers.discard(connection)
                self.workers.discard(threading.current_thread())
            connection.close()

    def revoke(self):
        self.closed.set()
        self.token = ''
        self.listener.close()
        with self.lock:
            for connection in tuple(self.peers):
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                connection.close()

    def close(self):
        self.revoke()
        self.thread.join(1)
        with self.lock:
            workers = tuple(self.workers)
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join(1)
        remove_owned_descriptor(self.path, self.instance_id)
