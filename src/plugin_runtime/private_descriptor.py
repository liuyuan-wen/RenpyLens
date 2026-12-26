import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from renpylens_sdk.contracts import ServiceError


def _restrict(path):
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        size = wintypes.DWORD(256)
        name = ctypes.create_unicode_buffer(size.value)
        if not ctypes.windll.advapi32.GetUserNameW(name, ctypes.byref(size)):
            raise OSError('Cannot resolve descriptor owner')
        # Restrict the temporary file before any credential bytes are written.
        result = subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r',
                                 name.value + ':(F)'], capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise OSError('Cannot restrict descriptor permissions')
    else:
        os.chmod(path, 0o600)


@contextmanager
def _descriptor_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / f'.{path.stem}.lock').open('a+b') as handle:
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            if handle.read(1) == b'':
                handle.write(b'0'); handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def _alive(pid):
    if type(pid) is not int or pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.OpenProcess.restype = wintypes.HANDLE
        api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        api.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        process = api.OpenProcess(0x1000, False, pid)
        if not process:
            return ctypes.get_last_error() == 5
        try:
            code = wintypes.DWORD()
            return not api.GetExitCodeProcess(process, ctypes.byref(code)) or code.value == 259
        finally:
            api.CloseHandle(process)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def write_private_descriptor(path, descriptor, *, busy_message='Profile already has an active instance'):
    path = Path(path)
    with _descriptor_lock(path):
        if path.exists():
            previous = json.loads(path.read_text('utf-8'))
            if _alive(previous.get('pid')):
                raise ServiceError('BUSY', busy_message)
        fd, temporary = tempfile.mkstemp(prefix=f'.{path.stem}-', dir=path.parent)
        os.close(fd)
        temporary = Path(temporary)
        try:
            _restrict(temporary)
            with temporary.open('w', encoding='utf-8') as handle:
                json.dump(descriptor, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def remove_owned_descriptor(path, instance_id, *, pid=None):
    path = Path(path)
    with _descriptor_lock(path):
        try:
            current = json.loads(path.read_text('utf-8'))
            if current.get('instance_id') == instance_id and (pid is None or current.get('pid') == pid):
                path.unlink()
        except (FileNotFoundError, ValueError):
            pass
