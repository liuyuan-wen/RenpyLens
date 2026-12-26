"""Console-only portable entry point; no host lifecycle is started here."""
import json
import sys


def _public_sdk():
    """Use the distributed public resource root in a frozen CLI.

    Loading the public package here also keeps file-relative schemas/templates
    separate from the host SDK's resources in the shared _internal directory.
    """
    if not getattr(sys, 'frozen', False):
        return
    from pathlib import Path
    import importlib.util
    directory = Path(sys._MEIPASS) / 'assets/plugin_development/python-sdk'
    spec = importlib.util.spec_from_file_location(
        'renpylens_sdk', directory / '__init__.py',
        submodule_search_locations=[str(directory)])
    package = importlib.util.module_from_spec(spec)
    sys.modules['renpylens_sdk'] = package
    spec.loader.exec_module(package)


def main(argv=None):
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments or arguments == ['--help'] or arguments == ['-h']:
        print('RenpyLensCLI sdk <command> [--json]\n'
              'Public plugin SDK: doctor, inspect, create, check, test, verify, package, install, status.\n'
              'Agent access: agent <command> [--json]. MCP stdio: mcp [--config-dir PATH].')
        return 0
    role, rest = arguments[0], arguments[1:]
    if role in ('sdk', '--sdk-test-worker'):
        _public_sdk()
        if role == 'sdk':
            from renpylens_sdk.cli import main as dispatch
        else:
            from renpylens_sdk.test_worker import main as dispatch
        return dispatch(rest)
    if role == 'agent':
        _public_sdk()
        from renpylens_sdk.agent_cli import main as dispatch
        return dispatch(rest)
    if role == 'mcp':
        _public_sdk()
        from renpylens_sdk.mcp_server import main as dispatch
        return dispatch(rest)
    code = 'INVALID_ARGUMENT'
    message = 'Unknown role; see --help'
    if '--json' in arguments:
        print(json.dumps({'ok': False, 'command': role, 'data': {}, 'error': {
            'code': code, 'stage': 'dispatch', 'message': message,
            'retryable': False, 'details': {}}}, ensure_ascii=False))
    else:
        print(f'{code}: {message}', file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
