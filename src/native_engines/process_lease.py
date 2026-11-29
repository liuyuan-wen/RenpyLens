"""Allow one RenpyLens native text connection per Windows process."""
import os
import threading


class NativeTextLease:
    def __init__(self, pid):
        self._handle = None
        self._lock = threading.Lock()
        if os.name != 'nt':
            return
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        create = kernel.CreateMutexW
        create.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        create.restype = wintypes.HANDLE
        self._close = kernel.CloseHandle
        self._close.argtypes = (wintypes.HANDLE,)
        self._close.restype = wintypes.BOOL
        ctypes.set_last_error(0)
        handle = create(None, False, f'Local\\RenpyLens.NativeText.{pid}')
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        if error == 183:  # ERROR_ALREADY_EXISTS
            self._close(handle)
            raise RuntimeError('RenpyLens is already connected to this game process')
        self._handle = handle

    def release(self):
        with self._lock:
            if self._handle:
                self._close(self._handle)
                self._handle = None
