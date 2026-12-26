"""Daily Agent commands using only the public SDK and AgentBridge."""
import contextlib
import io
import json
import sys

from .agent_client import AgentClient, agent_protocol
from .cli import ArgumentError, Parser, error_info, sanitize
from .contracts import ServiceError, validate


def read_changes(path):
    contract = agent_protocol()
    limit = contract['transport']['request_limit']
    try:
        if path == '-':
            raw = getattr(sys.stdin, 'buffer', sys.stdin).read(limit + 1)
            if isinstance(raw, str):
                raw = raw.encode('utf-8')
        else:
            with open(path, 'rb') as stream:
                raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ArgumentError('Changes exceed the Agent request size limit')
        changes = json.loads(raw.decode('utf-8'))
        schema = contract['tools']['workbench.preview']['params']['properties']['changes']
        validate(changes, schema, contract['$defs'])
        json.dumps(changes, ensure_ascii=False, allow_nan=False).encode('utf-8')
        return changes
    except ArgumentError:
        raise
    except (OSError, ValueError, RecursionError, ServiceError):
        raise ArgumentError('Expected a readable UTF-8 JSON array of workbench changes') from None


def parser():
    root = Parser(description=__doc__)
    commands = root.add_subparsers(dest='command', required=True)
    for name in ('capabilities', 'status', 'diagnose', 'current', 'history', 'wait', 'follow', 'configure'):
        child = commands.add_parser(name)
        child.set_defaults(tool={'capabilities': 'host.capabilities', 'diagnose': 'diagnostics.snapshot',
                                 'follow': 'session.wait'}.get(name, 'session.'+name))
    games = commands.add_parser('games').add_subparsers(dest='game_command', required=True)
    for name in ('list', 'detect', 'progress', 'select', 'start', 'attach'):
        child = games.add_parser(name)
        child.set_defaults(tool='games.'+name)
        if name == 'list':
            child.add_argument('--query')
            child.add_argument('--offset', type=int)
            child.add_argument('--limit', type=int)
        elif name == 'detect':
            child.add_argument('path')
        else:
            child.add_argument('game_id')
        if name in ('select', 'start', 'attach'):
            child.add_argument('--expected-session', required=True)
        if name == 'attach':
            child.add_argument('--pid', type=int)
    characters = commands.add_parser('characters').add_subparsers(required=True)
    observed = characters.add_parser('observed')
    observed.set_defaults(tool='characters.observed')
    observed.add_argument('--query')
    observed.add_argument('--limit', type=int)
    workbench = commands.add_parser('workbench').add_subparsers(required=True)
    query = workbench.add_parser('query')
    query.set_defaults(tool='workbench.query')
    query.add_argument('--game-id', required=True)
    query.add_argument('--target-lang', required=True)
    query.add_argument('--search')
    query.add_argument('--status', choices=('all', 'missing', 'manual'))
    query.add_argument('--entry-type', choices=('dialogue', 'choice', 'interface'))
    query.add_argument('--offset', type=int)
    query.add_argument('--limit', type=int)
    preview = workbench.add_parser('preview')
    preview.set_defaults(tool='workbench.preview')
    preview.add_argument('--scope-ref', required=True)
    preview.add_argument('--changes', required=True, help='UTF-8 JSON file or - for stdin')
    preview.add_argument('--mode', choices=('fill_missing', 'replace_machine'))
    commit = workbench.add_parser('commit')
    commit.set_defaults(tool='workbench.commit')
    commit.add_argument('--preview-id', required=True)
    history = commands.choices['history']
    history.add_argument('--limit', type=int)
    current = history.add_mutually_exclusive_group()
    current.add_argument('--include-current', dest='include_current', action='store_true', default=None)
    current.add_argument('--no-current', dest='include_current', action='store_false')
    history.add_argument('--kind', choices=('all', 'dialogue', 'choice'))
    for name in ('wait', 'follow'):
        child = commands.choices[name]
        child.add_argument('--after')
        child.add_argument('--timeout-ms', type=int)
        child.add_argument('--limit', type=int)
    configure = commands.choices['configure']
    configure.add_argument('--expected-session', required=True)
    configure.add_argument('--target-lang')
    configure.add_argument('--display-mode', choices=('overlay', 'embedded'))
    return root


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    machine = '--json' in argv
    argv = [item for item in argv if item != '--json']
    name, config_dir, following = 'unknown', None, False
    def emit(data, error=None):
        envelope = sanitize({'ok': error is None, 'command': 'agent.'+name, 'data': data, 'error': error})
        print(json.dumps(envelope, ensure_ascii=False, allow_nan=False,
                         indent=None if machine or following else 2), flush=True)
    try:
        # Global options may occur before or after any subcommand.
        while '--config-dir' in argv:
            index = argv.index('--config-dir')
            if index+1 >= len(argv):
                raise ArgumentError('Missing config directory')
            config_dir = argv[index+1]
            del argv[index:index+2]
        args = parser().parse_args(argv)
        following = args.command == 'follow'
        name = 'follow' if following else args.tool
        params = {key: value for key, value in vars(args).items()
                  if key not in ('command', 'game_command', 'tool') and value is not None}
        if args.tool == 'workbench.preview':
            params['changes'] = read_changes(args.changes)
        if args.command == 'configure' and set(params) == {'expected_session'}:
            raise ArgumentError('Specify a configuration change')
        with contextlib.redirect_stdout(io.StringIO()):
            client = AgentClient(config_dir)
        with client:
            while True:
                with contextlib.redirect_stdout(io.StringIO()):
                    data = client.call(args.tool, params)
                emit(data)
                if not following:
                    return 0
                if 'cursor' not in data:
                    raise ServiceError('PROTOCOL_MISMATCH', 'Agent follow response has no cursor')
                params['after'] = data['cursor']
    except (Exception, KeyboardInterrupt) as failure:
        if isinstance(failure, KeyboardInterrupt):
            # follow output stays NDJSON even when interrupted between waits.
            return 130
        exit_code, code, stage = error_info(failure, name)
        if code == 'INVALID_ARGUMENT': exit_code = 2
        elif code in ('AGENT_UNAVAILABLE', 'AUTHENTICATION', 'PROTOCOL_MISMATCH'): exit_code = 5
        emit({}, {'code': code, 'stage': stage, 'message': str(failure),
                  'retryable': exit_code in (5, 8), 'details': {}})
        return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
