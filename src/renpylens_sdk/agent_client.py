"""Public, bounded loopback client for the independent AgentBridge."""
import json
from pathlib import Path
import socket
import struct
import sys
import time

from .contracts import ServiceError, validate
from .paths import profile_directory


def agent_protocol():
    """Load the one public contract in source, installed SDK or frozen CLI."""
    package = Path(__file__).resolve().parent
    if getattr(sys, 'frozen', False):
        candidates = [Path(sys._MEIPASS)/'assets/plugin_development/protocol/agent-tools.json']
    else:
        candidates = [package/'agent-tools.json', package.parents[1]/'protocol/agent-tools.json']
    for candidate in candidates:
        if candidate.is_file():
            return json.loads(candidate.read_text(encoding='utf-8'))
    raise ServiceError('PROTOCOL_MISMATCH', 'Public Agent protocol resource is missing')


class AgentClient:
    """One sequential connection; close it to cancel an outstanding wait."""
    def __init__(self, config_dir=None, *, timeout=5):
        self.socket = None
        self.sequence = 0
        self.contract = agent_protocol()
        self.timeout = timeout
        try:
            path = profile_directory(config_dir)/'agent-bridge.json'
            with path.open('rb') as handle:
                raw = handle.read(65537)
            if len(raw) > 65536:
                raise ValueError()
            descriptor = json.loads(raw)
            if not isinstance(descriptor, dict):
                raise ValueError()
            if type(descriptor.get('protocol')) is not int or descriptor['protocol'] != 1:
                raise ServiceError('PROTOCOL_MISMATCH', 'Unsupported Agent protocol')
            port, token = descriptor.get('port'), descriptor.get('token')
            if (type(port) is not int or not 1 <= port <= 65535 or
                    not isinstance(token, str) or not 1 <= len(token) <= 256 or
                    descriptor.get('transport') != 'tcp'):
                raise ValueError()
            self.socket = socket.create_connection(('127.0.0.1', port), timeout)
            self._send({'protocol': 1, 'token': token})
            hello = self._receive(timeout)
            if 'error' in hello:
                self._raise_remote(hello['error'])
            if (type(hello.get('protocol')) is not int or hello['protocol'] != 1 or
                    hello.get('instance_id') != descriptor.get('instance_id') or
                    not isinstance(hello.get('instance_id'), str)):
                raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent handshake')
        except BaseException as error:
            self.close()
            if isinstance(error, (OSError, ValueError, EOFError)):
                raise ServiceError('AGENT_UNAVAILABLE', 'Agent bridge is unavailable; check External AI access in Settings') from None
            raise

    def _send(self, value):
        data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(data) > self.contract['transport']['request_limit']:
            raise ServiceError('INVALID_ARGUMENT', 'Agent request exceeds frame limit')
        self.socket.sendall(struct.pack('!I', len(data)) + data)

    def _receive(self, timeout):
        deadline = time.monotonic() + timeout
        def exact(count):
            data = bytearray()
            while len(data) < count:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError()
                self.socket.settimeout(remaining)
                chunk = self.socket.recv(count-len(data))
                if not chunk:
                    raise EOFError()
                data.extend(chunk)
            return data
        size, = struct.unpack('!I', exact(4))
        if not 0 < size <= self.contract['transport']['response_limit']:
            raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent response frame')
        def invalid_constant(_):
            raise ValueError()
        value = json.loads(exact(size).decode('utf-8'), parse_constant=invalid_constant)
        if not isinstance(value, dict):
            raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent response')
        return value

    def _raise_remote(self, error):
        try:
            validate(error, self.contract['$defs']['error'], self.contract['$defs'])
        except ServiceError:
            raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent error response') from None
        raise ServiceError(error['code'], error['message'])

    def call(self, tool, params=None):
        params = {} if params is None else params
        if tool not in self.contract['tools']:
            raise ServiceError('UNKNOWN_TOOL', 'Unknown Agent tool')
        schema = self.contract['tools'][tool]
        try:
            validate(params, schema['params'], self.contract['$defs'])
        except ServiceError:
            raise ServiceError('INVALID_ARGUMENT', 'Invalid Agent tool arguments') from None
        self.sequence += 1
        try:
            self.socket.settimeout(self.timeout)
            self._send({'id': self.sequence, 'tool': tool, 'params': params})
            response = self._receive(max(self.timeout, params.get('timeout_ms', 0)/1000+5))
            if (type(response.get('id')) is not int or response['id'] != self.sequence or
                    set(response) not in ({'id', 'result'}, {'id', 'error'})):
                raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent response envelope')
            if 'error' in response:
                self._raise_remote(response['error'])
            try:
                validate(response['result'], schema['result'], self.contract['$defs'])
            except ServiceError:
                raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent result schema') from None
            return response['result']
        except TimeoutError:
            self.close()
            raise ServiceError('TIMEOUT', 'Agent request timed out') from None
        except (OSError, EOFError):
            self.close()
            raise ServiceError('AGENT_UNAVAILABLE', 'Agent connection closed') from None
        except (ValueError, UnicodeError):
            self.close()
            raise ServiceError('PROTOCOL_MISMATCH', 'Invalid Agent JSON response') from None
        except ServiceError as error:
            if error.code == 'PROTOCOL_MISMATCH':
                self.close()
            raise

    def close(self):
        if self.socket is not None:
            self.socket.close()
            self.socket = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
