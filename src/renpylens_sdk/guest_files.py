"""Owned binary I/O cache for legacy Windows guest loader path limits."""
from __future__ import unicode_literals
import hashlib
import json
import os
import sys
import tempfile


def guest_io_path(path, resolve=True):
    """Windows extended paths belong only at the native file I/O boundary."""
    if sys.platform != 'win32':
        return path
    path = os.path.abspath(path)
    if resolve:
        path = os.path.realpath(path)
    if path.startswith('\\\\?\\'):
        return path
    if path.startswith('\\\\'):
        return '\\\\?\\UNC\\' + path[2:]
    return '\\\\?\\' + path

OWNER = 'RenpyLens native guest cache 1'


def _loader_path(path):
    """Resolve identity while keeping legacy loaders on ordinary Windows paths."""
    path = os.path.realpath(os.path.abspath(path))
    if sys.platform == 'win32':
        if path.startswith('\\\\?\\UNC\\'):
            return '\\\\' + path[8:]
        if path.startswith('\\\\?\\') and len(path) >= 7 and path[5:7] == ':\\':
            return path[4:]
    return path


def _owned_root(root):
    io_root = guest_io_path(root)
    if not os.path.exists(io_root):
        parent = os.path.dirname(io_root)
        try:
            os.makedirs(parent)
        except OSError:
            if not os.path.isdir(parent):
                raise
        stage = tempfile.mkdtemp(prefix='.creating-', dir=parent)
        marker = os.path.join(stage, 'owner.json')
        try:
            with open(marker, 'wb') as stream:
                stream.write(json.dumps({'owner': OWNER}).encode('utf-8'))
            try:
                os.rename(stage, io_root)
            except OSError:
                if not os.path.isdir(io_root):
                    raise
        finally:
            if os.path.isdir(stage):
                if os.path.exists(marker):
                    os.unlink(marker)
                os.rmdir(stage)
    marker_path = os.path.join(io_root, 'owner.json')
    if not os.path.isfile(marker_path):
        raise ValueError('guest-cache-not-owned')
    with open(marker_path, 'rb') as stream:
        marker = json.loads(stream.read().decode('utf-8'))
    if marker.get('owner') != OWNER:
        raise ValueError('guest-cache-not-owned')
    return io_root


def _open_binary_read(path):
    if sys.platform != 'win32':
        return open(path, 'rb')
    import ctypes
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32,
        ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
        ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    # A concurrent MoveFileEx publishes the name before closing its DELETE
    # handle. Permit that handle while still hashing the complete opened file.
    handle = kernel.CreateFileW(path, 0x80000000, 7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    try:
        return os.fdopen(descriptor, 'rb')
    except BaseException:
        os.close(descriptor)
        raise


def cache_binary(content, digest, module_name):
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError('guest-binary-hash-mismatch')
    modules = {'rl_renpy_prediction':'.pyd', 'rl_renpy_embedded':'.pyd',
               'rl_nw_prefetch':'.node', 'rl_nw_embedded':'.node'}
    if module_name not in modules:
        raise ValueError('guest-cache-module-invalid')
    suffix = modules[module_name]
    user = os.environ.get('LOCALAPPDATA')
    if not user:
        raise ValueError('guest-cache-root-unavailable')
    if sys.version_info[0] == 2 and isinstance(user, str):
        user = user.decode(sys.getfilesystemencoding())
    root = _loader_path(os.path.join(user,
        'RenpyLens', 'native-guests', 'v1'))
    load_path = os.path.join(root, digest, module_name+suffix)
    if len(load_path) >= 260:
        raise ValueError('guest-cache-path-too-long')
    io_root = _owned_root(root)
    folder = os.path.join(io_root, digest)
    try:
        os.mkdir(folder)
    except OSError:
        if not os.path.isdir(folder):
            raise
    destination = os.path.join(folder, module_name+suffix)
    if not os.path.exists(destination):
        descriptor, temporary = tempfile.mkstemp(prefix='.binary-', dir=folder)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(content)
            try:
                os.rename(temporary, destination)
            except OSError:
                if not os.path.isfile(destination):
                    raise
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    with _open_binary_read(destination) as stream:
        if hashlib.sha256(stream.read()).hexdigest() != digest:
            raise ValueError('guest-cache-content-mismatch')
    return load_path
