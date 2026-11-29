"""Small synchronous event primitive for services and their UI adapters."""
from threading import RLock


class Signal:
    def __init__(self):
        self._callbacks = []
        self._lock = RLock()

    def connect(self, callback):
        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def disconnect(self, callback):
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)

    def emit(self, *args):
        with self._lock:
            callbacks = tuple(self._callbacks)
        for callback in callbacks:
            callback(*args)
