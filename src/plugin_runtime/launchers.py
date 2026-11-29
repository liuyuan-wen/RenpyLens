"""Source and executable plugins share one authenticated process transport."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import sys


def platform_key():
    system = {'Windows': 'windows', 'Darwin': 'macos'}.get(platform.system(), platform.system().lower())
    machine = platform.machine().lower()
    architecture = {'amd64': 'x64', 'x86_64': 'x64', 'aarch64': 'arm64'}.get(machine, machine)
    return f'{system}-{architecture}'


from renpylens_sdk.versions import version_matches


def validate_runtime(manifest, host_version=None):
    if manifest.platforms and platform_key() not in manifest.platforms:
        raise ValueError('Plugin does not support ' + platform_key())
    if manifest.requires_host:
        if host_version is not None and not version_matches(host_version, manifest.requires_host):
            raise ValueError('Plugin requires host ' + manifest.requires_host)
    if manifest.runtime['kind'] == 'python':
        module, cls = manifest.entrypoint.split(':')
        if not module or not all(part.isidentifier() for part in module.split('.')) or not cls.isidentifier():
            raise ValueError('entrypoint must be module:Class')
        abi = manifest.runtime.get('python_abi')
        current = f'cp{sys.version_info.major}{sys.version_info.minor}'
        if abi and abi != current and abi != 'abi3':
            raise ValueError(f'Plugin requires Python ABI {abi}; host uses {current}')
    else:
        target = manifest.runtime.get('targets', {}).get(platform_key())
        if not target:
            raise ValueError('Plugin has no executable for ' + platform_key())
        root = manifest.path.resolve()
        path = (root / target['path']).resolve()
        if not path.is_relative_to(root) or path == root:
            raise ValueError('Plugin executable must be inside its directory')


def launch_command(manifest, port, token):
    validate_runtime(manifest)
    env = os.environ.copy()
    env.update(RENPYLENS_PLUGIN_PORT=str(port), RENPYLENS_PLUGIN_TOKEN=token,
               RENPYLENS_PLUGIN_ROOT=str(manifest.path.resolve()),
               RENPYLENS_PLUGIN_ENTRYPOINT=manifest.entrypoint)
    if manifest.runtime['kind'] == 'executable':
        target = manifest.runtime['targets'][platform_key()]
        program = (manifest.path / target['path']).resolve()
        if not program.is_file():
            raise ValueError('Plugin executable is missing: ' + target['path'])
        return [str(program), *target.get('args', [])], env
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--renpylens-plugin-worker'], env
    return [sys.executable, str(Path(__file__).resolve().parents[1] / 'runtime.py'),
            '--renpylens-plugin-worker'], env
