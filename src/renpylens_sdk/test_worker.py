"""Isolated unittest worker with a dedicated machine result channel."""
import argparse
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


class TestFailure(RuntimeError):
    def __init__(self, code, data):
        super().__init__(code)
        self.code, self.data = code, data


def run_tests(root, *, timeout=60):
    from .developer import check_plugin
    check_plugin(root)
    with tempfile.TemporaryDirectory(prefix='renpylens-tests-') as temporary:
        result_path = Path(temporary)/'result.json'
        arguments = [str(Path(root).resolve()), str(result_path)]
        command = [sys.executable, '--sdk-test-worker', *arguments] if getattr(sys, 'frozen', False) else [sys.executable, '-B', '-m', 'renpylens_sdk.test_worker', *arguments]
        environment = os.environ.copy()
        sdk = Path(__file__).resolve().parent
        if not getattr(sys, 'frozen', False):
            import shutil
            staged = Path(temporary)/'sdk'/'renpylens_sdk'
            staged.mkdir(parents=True)
            # Explicit public module set; host implementation files never enter the worker.
            modules = ('__init__ aliases authoring authoring_services authoring_types batch client clients codegen contracts developer development '
                       'diagnostics entities errors fes fes_capture game_extensions game_plugin http interface_text json_chunks '
                       'model_probe names ocr paths ports recognition renpy_source repository results rgss3_text rpc script_expression '
                       'script_resources snapshots sse standard_ui storage story testing translation_quality translation_types typography ui versions '
                       'test_worker scenarios packaging').split()
            for module in modules: shutil.copyfile(sdk/(module+'.py'), staged/(module+'.py'))
            shutil.copyfile(sdk/'authoring_types.py', staged/'types_generated.py')
            shutil.copyfile(sdk/'authoring_manifest.json', staged/'authoring_manifest.json')
            shutil.copyfile(sdk/'authoring_manifest.json', staged/'manifest_schema.json')
            (staged/'services_generated.py').write_text('from .authoring_services import CATALOG, DEFINITIONS, EVENTS, SERVICES\n', encoding='utf-8')
            environment['PYTHONPATH'] = str(staged.parent)
        else:
            environment.pop('PYTHONPATH', None)
        environment['PYTHONDONTWRITEBYTECODE'] = '1'
        with (Path(temporary)/'output').open('w+b') as output:
            process = subprocess.Popen(command, cwd=temporary, env=environment, stdout=output, stderr=output)
            try:
                process.wait(timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
                process.kill(); process.wait()
                if isinstance(error, KeyboardInterrupt): raise
                raise TimeoutError('Test worker timed out') from error
            output.seek(0, 2)
            size = output.tell()
            output.seek(max(0, size-16384))
            # Output is intentionally not returned: plugin output may contain credentials.
            if not result_path.is_file(): raise TestFailure('WORKER_CRASH', {'returncode': process.returncode})
            try:
                if result_path.stat().st_size > 1024*1024: raise ValueError('Worker result exceeds limit')
                result = json.loads(result_path.read_text(encoding='utf-8'))
                if not isinstance(result, dict) or any(type(result.get(key)) is not int or result[key] < 0 for key in ('tests','failures','errors','skipped')):
                    raise ValueError('Invalid test statistics')
            except (ValueError, OSError) as error: raise TestFailure('INVALID_WORKER_RESULT', {}) from error
            result['output_bytes'] = size
            if result['tests'] == 0: raise TestFailure('NO_TESTS', result)
            if result['tests'] == result['skipped']: raise TestFailure('ALL_TESTS_SKIPPED', result)
            if process.returncode or result['failures'] or result['errors']: raise TestFailure('TEST_FAILED', result)
            return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('result', type=Path)
    args = parser.parse_args(argv)
    # Pin the public SDK modules before any plugin or vendor imports.
    from . import authoring_services
    sys.modules['renpylens_sdk.services_generated'] = authoring_services
    from . import testing, authoring, developer
    sdk_root = Path(__file__).resolve().parent.parent
    sys.path[:] = [str(sdk_root)] + [p for p in sys.path if p and Path(p).resolve() not in (args.directory.resolve(), args.directory.resolve()/'vendor')]
    sys.path.extend([str(args.directory.resolve()), str(args.directory.resolve()/'vendor')])
    os.chdir(args.directory)
    started = time.monotonic()
    suite = unittest.defaultTestLoader.discover(str(args.directory), pattern='test*.py')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    import re
    locations = []
    for case, trace in (result.failures+result.errors)[:100]:
        frames = re.findall(r'File "([^"]+)", line ([0-9]+)', trace)[-10:]
        locations.append({'test': case.id(), 'locations': [{'file': path, 'line': int(line)} for path, line in frames]})
    data = {'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
            'skipped': len(result.skipped), 'duration': time.monotonic()-started,
            'failed_tests': [case.id() for case, _ in result.failures+result.errors][:100], 'failure_locations': locations,
            'cleanup': 'completed' if result.wasSuccessful() else 'unconfirmed'}
    args.result.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return 0 if result.wasSuccessful() else 4


if __name__ == '__main__':
    raise SystemExit(main())
