"""Shared SDK command dispatcher and stable machine output."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
from .contracts import ServiceError
from .developer import create_plugin, check_plugin, validate_manifest, package_plugin


class ArgumentError(ValueError): pass


class Parser(argparse.ArgumentParser):
    def error(self, message): raise ArgumentError(message)


def parser():
    root = Parser(description=__doc__)
    commands = root.add_subparsers(dest='command', required=True)
    create = commands.add_parser('create')
    create.add_argument('directory', type=Path)
    create.add_argument('--id', required=True)
    create.add_argument('--template', choices=('command','application','text','background','translator','service','web'), default='command')
    create.add_argument('--service')
    for name in ('check','types','test','package','dev','session','verify'):
        child = commands.add_parser(name)
        child.add_argument('directory', type=Path)
    types = commands.choices['types']
    types.add_argument('--language', choices=('python','typescript','all'), default='all')
    types.add_argument('--output', type=Path)
    commands.choices['test'].add_argument('--timeout', type=positive_seconds, default=60)
    package = commands.choices['package']
    package.add_argument('output', type=Path, nargs='?')
    group = package.add_mutually_exclusive_group()
    group.add_argument('--dry-run', action='store_true')
    group.add_argument('--verify', action='store_true')
    doctor = commands.add_parser('doctor')
    doctor.add_argument('directory', type=Path, nargs='?')
    inspect = commands.add_parser('inspect')
    target = inspect.add_mutually_exclusive_group()
    target.add_argument('service', nargs='?')
    target.add_argument('--event')
    for flag in ('offline','all','summary'): inspect.add_argument('--'+flag, action='store_true')
    verify = commands.choices['verify']
    verify.add_argument('--live', action='store_true')
    verify.add_argument('--command', dest='command_id')
    verify.add_argument('--inputs', type=json_object, default={})
    verify.add_argument('--context', type=json_object, default={})
    verify.add_argument('--timeout', type=positive_seconds, default=60)
    install = commands.add_parser('install')
    install.add_argument('source', type=Path)
    install.add_argument('--enable', action='store_true')
    install.add_argument('--sha256')
    install.add_argument('--replace-version')
    install.add_argument('--timeout', type=positive_seconds, default=60)
    status = commands.add_parser('status')
    status.add_argument('plugin_id')
    for name in ('dev','session','verify'): commands.choices[name].add_argument('--replace', action='store_true')
    commands.choices['dev'].add_argument('--watch', action='store_true')
    for name in ('dev','session','verify','doctor','inspect','install','status'): commands.choices[name].add_argument('--config-dir', type=Path)
    return root


def positive_seconds(value):
    import math
    try: number = float(value)
    except ValueError: raise argparse.ArgumentTypeError('timeout must be a number')
    if not math.isfinite(number) or number <= 0: raise argparse.ArgumentTypeError('timeout must be positive and finite')
    return number


def json_object(value):
    try: result = json.loads(value)
    except ValueError: raise argparse.ArgumentTypeError('Expected a JSON object')
    if not isinstance(result, dict): raise argparse.ArgumentTypeError('Expected a JSON object')
    return result


def dispatch(args):
    name = args.command
    if name == 'create':
        create_plugin(args.directory, args.id, args.template, service=args.service)
        return {'plugin_id': args.id}
    if name == 'check':
        manifest = check_plugin(args.directory)
        return {'plugin_id': manifest['id'], 'version': manifest['version']}
    if name == 'package':
        if not args.dry_run and args.output is None: raise ArgumentError('output ZIP is required')
        return package_plugin(args.directory, args.output, dry_run=args.dry_run, verify=args.verify)
    if name == 'types':
        from .codegen import plugin_python, plugin_typescript
        manifest = json.loads((args.directory/'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        if args.output and args.language == 'all': raise ArgumentError('--output requires one language')
        paths = []
        for language, filename, generate in (('python','services_generated.py',plugin_python), ('typescript','services.d.ts',plugin_typescript)):
            if args.language in ('all', language):
                target = args.output or args.directory/filename
                target.write_text(generate(manifest), encoding='utf-8')
                paths.append(str(target))
        return {'files': paths}
    if name == 'test':
        from .test_worker import run_tests
        return run_tests(args.directory, timeout=args.timeout)
    from . import development
    if name == 'doctor': return development.doctor(args.directory, config_dir=args.config_dir)
    if name == 'inspect':
        from .authoring import inspect_catalog
        description = None
        if not args.offline:
            with development.DevelopmentClient(args.config_dir) as client: description = client.call('inspect')
        return inspect_catalog(service=args.service, event=args.event, summary=args.summary, all_audiences=args.all, online=description)
    if name == 'verify': return development.verify(args.directory, live=args.live, command=args.command_id, inputs=args.inputs, context=args.context, timeout=args.timeout, config_dir=args.config_dir, replace=args.replace)
    if name == 'install': return development.install(args.source, enable=args.enable, sha256=args.sha256, replace_version=args.replace_version, config_dir=args.config_dir, timeout=args.timeout)
    if name == 'status': return development.status(args.plugin_id, config_dir=args.config_dir)
    if name == 'dev':
        development.develop(args.directory, config_dir=args.config_dir, replace=args.replace, watch=args.watch)
        return {}


def error_info(error, command):
    from .test_worker import TestFailure
    code = getattr(error, 'code', None)
    from . import PluginCancelled
    if isinstance(error, (KeyboardInterrupt, PluginCancelled)): return 130, 'CANCELLED', 'cancel'
    if isinstance(error, (TimeoutError, __import__('subprocess').TimeoutExpired)) or code in ('TIMEOUT','REQUEST_TIMEOUT'): return 8, code or 'TIMEOUT', 'timeout'
    if isinstance(error, ArgumentError): return 2, 'INVALID_ARGUMENT', 'arguments'
    if isinstance(error, TestFailure): return 4, code, 'test'
    if isinstance(error, LookupError) and str(error) in ('UNKNOWN_SERVICE','UNKNOWN_EVENT'): return 3, str(error), 'inspect'
    if code in ('AUTHENTICATION','PERMISSION_DENIED','INSTALL_DISABLED','REPLACEMENT_REQUIRED','REPLACE_REQUIRED','RESTART_REQUIRED','OWNER_CONFLICT','PLUGIN_OWNED') or code and any(part in code for part in ('DENIED','CONFLICT','REPLACEMENT','RESTART_REQUIRED')): return 6, code, command
    if code and code.startswith(('HOST_','PROTOCOL_')): return 5, code, 'connect'
    if code and code.startswith(('PLUGIN_','TASK_','INSTALL_','ENABLE_','CLEANUP_')): return 7, code, command
    if isinstance(error, (ValueError, SyntaxError)) or code in ('INVALID_VALUE','INVALID_SCHEMA','PACKAGE_HASH_MISMATCH'): return 3, code or 'VALIDATION_FAILED', 'validation'
    if isinstance(error, OSError): return (5 if command in ('inspect','status','verify','install') else 3), code or 'IO_ERROR', command
    if isinstance(error, ServiceError): return 7, code, command
    return 1, code or 'INTERNAL_ERROR', command


def sanitize(value, *, names=False):
    if isinstance(value, dict):
        # Schema/catalog maps contain names, not runtime credentials.
        return {str(key): sanitize(item, names=str(key) in ('methods', 'properties', '$defs'))
                for key, item in value.items() if names or str(key).lower() not in
                ('token','access_token','refresh_token','password','secret','api_key','authorization','credentials','environment')}
    if isinstance(value, (list, tuple)): return [sanitize(item) for item in value]
    if isinstance(value, Path): return str(value)
    if isinstance(value, str):
        import re
        return re.sub(r'(?i)(bearer\s+|(?:token|password|api[_-]?key|secret)\s*[=:]\s*)[^\s,;]+', r'\1[REDACTED]', value)
    return value


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'): stream.reconfigure(encoding='utf-8')
    argv = list(sys.argv[1:] if argv is None else argv)
    machine = '--json' in argv
    argv = [item for item in argv if item != '--json']
    name = next((item for item in argv if not item.startswith('-')), 'unknown')
    data, error, exit_code = {}, None, 0
    try:
        args = parser().parse_args(argv)
        name = args.command
        if name == 'session':
            from .development_session import run_session
            return run_session(args.directory, replace=args.replace, config_dir=args.config_dir, json_output=machine)
        if machine and name == 'dev': raise ArgumentError('dev is interactive; use verify --live --json')
        # Only interactive dev writes directly; all other commands have one output owner.
        if name == 'dev': data = dispatch(args)
        else:
            with contextlib.redirect_stdout(io.StringIO()): data = dispatch(args)
    except (Exception, KeyboardInterrupt) as failure:
        exit_code, code, stage = error_info(failure, name)
        data = getattr(failure, 'data', {})
        # Validation errors name fields and paths; remote messages are redacted below.
        error = {'code': code, 'stage': stage, 'message': 'Invalid command arguments; see --help' if isinstance(failure, ArgumentError) else str(failure), 'retryable': exit_code in (5,8), 'details': getattr(failure, 'details', None) or {}}
    envelope = sanitize({'ok': error is None, 'command': 'sdk.'+name, 'data': data, 'error': error})
    if machine: print(json.dumps(envelope, ensure_ascii=False, allow_nan=False))
    elif name == 'inspect' and error is None: print(json.dumps(sanitize(data), ensure_ascii=False, indent=2))
    elif error: print(error['code']+': '+sanitize(error['message']), file=sys.stderr)
    elif name != 'dev': print(json.dumps(sanitize(data), ensure_ascii=False, indent=2))
    return exit_code
