"""Serial MCP stdio adapter for the public Agent contract."""
import argparse
from contextlib import redirect_stdout
import json
import re
import sys

from .agent_client import AgentClient, agent_protocol
from .contracts import ServiceError, validate

VERSION = '2025-11-25'
MAX_LINE = 1024 * 1024


def _input_schema(params, definitions):
    used = {}

    def collect(node):
        if isinstance(node, list):
            for item in node:
                collect(item)
        elif isinstance(node, dict):
            if '$ref' in node:
                key = node['$ref'].removeprefix('#/$defs/')
                if key not in used:
                    used[key] = definitions[key]
                    collect(used[key])
            for child in node.values():
                collect(child)

    collect(params)
    return {**params, '$defs': used}


def _error(request_id, code, message):
    return {'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}}


def _tool_result(data, failed=False):
    return {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}],
            'structuredContent': data, 'isError': failed}


class Server:
    def __init__(self, config_dir):
        self.config_dir = config_dir
        contract = agent_protocol()
        self.definitions = contract['$defs']
        self.names = {}
        self.tools = []
        for original, spec in contract['tools'].items():
            name = original.replace('.', '_')
            if not re.fullmatch('[a-zA-Z0-9_-]{1,64}', name) or name in self.names:
                raise ValueError('Invalid or duplicate MCP tool name')
            self.names[name] = (original, spec)
            self.tools.append({
                'name': name, 'description': spec['description'],
                'inputSchema': _input_schema(spec['params'], self.definitions),
                'annotations': {'readOnlyHint': spec['permission'] == 'read'},
            })

    def call(self, params):
        name = params.get('name')
        arguments = params.get('arguments', {})
        if not isinstance(name, str) or name not in self.names or not isinstance(arguments, dict):
            return None
        original, spec = self.names[name]
        try:
            validate(arguments, spec['params'], self.definitions)
        except ServiceError:
            return None

        # Rediscover the current instance per call. A lost reply may mean
        # a control operation already ran, so never retry it here.
        try:
            with AgentClient(self.config_dir) as client:
                data = client.call(original, arguments)
        except ServiceError as exc:
            # Only the public enum is safe to echo, never remote messages.
            code = exc.code if exc.code in self.definitions['error']['properties']['code']['enum'] else 'AGENT_ERROR'
            return _tool_result({'error': {'code': code, 'message': 'Agent request failed'}}, True)
        status = data.get('status')
        if status and status != 'available':
            return _tool_result({'status': status}, True)
        return _tool_result(data)

    def dispatch(self, request):
        if (not isinstance(request, dict) or request.get('jsonrpc') != '2.0'
                or not isinstance(request.get('method'), str)
                or ('id' in request and type(request['id']) not in (int, str))):
            return _error(None, -32600, 'Invalid Request')
        if 'id' not in request:
            return None
        request_id = request['id']
        method = request['method']
        params = request.get('params', {})
        invalid = _error(request_id, -32602, 'Invalid params')
        if not isinstance(params, dict):
            return invalid
        if method == 'initialize':
            if not isinstance(params.get('protocolVersion', VERSION), str):
                return invalid
            result = {'protocolVersion': VERSION, 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'renpylens', 'version': '1.0.0'}}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': self.tools}
        elif method == 'tools/call':
            result = self.call(params)
            if result is None:
                return invalid
        else:
            return _error(request_id, -32601, 'Method not found')
        return {'jsonrpc': '2.0', 'id': request_id, 'result': result}


def _invalid_constant(value):
    raise ValueError('Invalid JSON number')


def _serve(server, source, output):
    while line := source.readline(MAX_LINE + 2):
        if len(line.removesuffix(b'\n').removesuffix(b'\r')) > MAX_LINE:
            while line and not line.endswith(b'\n'):
                line = source.readline(MAX_LINE + 2)
            response = _error(None, -32600, 'Invalid Request')
        else:
            try:
                request = json.loads(line.decode('utf-8'), parse_constant=_invalid_constant)
            except (ValueError, RecursionError):
                response = _error(None, -32700, 'Parse error')
            else:
                try:
                    response = server.dispatch(request)
                except Exception:
                    response = _error(request.get('id'), -32603, 'Internal error')
        if response is not None:
            output.write(json.dumps(response, allow_nan=False).encode('utf-8') + b'\n')
            output.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(prog='RenpyLensCLI mcp', allow_abbrev=False)
    parser.add_argument('--config-dir')
    try:
        with redirect_stdout(sys.stderr):
            args = parser.parse_args(argv)
        _serve(Server(args.config_dir), sys.stdin.buffer, sys.stdout.buffer)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
