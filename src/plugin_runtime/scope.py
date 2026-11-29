"""Reversible registrations and cancellation owned by one plugin generation."""
from __future__ import annotations

from contextlib import contextmanager
import threading

from renpylens_sdk.contracts import ServiceError


class ResourceScope:
    def __init__(self, owner, generation=0):
        self.owner, self.generation = owner, generation
        self.cancelled = threading.Event()
        self._condition = threading.Condition(threading.RLock())
        self._releases = []
        self._preparations = []
        self._calls = 0
        self._threads = {}
        self.closed = False
        self._closing = False
        self._cleanup_errors = None

    @property
    def cleanup_errors(self):
        with self._condition:
            return list(self._cleanup_errors or ())

    def defer(self, release, *, last=False):
        with self._condition:
            if self.closed or self.cancelled.is_set():
                raise ServiceError("PLUGIN_STOPPED", f"Plugin stopped: {self.owner}")
            if last: self._releases.insert(0, release)
            else: self._releases.append(release)
        return release

    def before_stop(self, prepare):
        self._preparations.append(prepare)

    def prepare_stop(self):
        errors = []
        for prepare in self._preparations:
            try: prepare()
            except Exception as error: errors.append(error)
        return errors

    @contextmanager
    def call(self, *, cleanup=False):
        with self._condition:
            if self.closed or self.cancelled.is_set() and not cleanup:
                raise ServiceError("PLUGIN_STOPPED", f"Plugin stopped: {self.owner}")
            self._calls += 1
            thread = threading.get_ident()
            self._threads[thread] = self._threads.get(thread,0)+1
        try:
            yield
            if self.cancelled.is_set() and not cleanup:
                raise ServiceError("PLUGIN_STOPPED", f"Discarded a late result from {self.owner}")
        finally:
            with self._condition:
                self._calls -= 1
                self._threads[thread] -= 1
                if not self._threads[thread]: self._threads.pop(thread)
                self._condition.notify_all()

    def stop(self):
        self.cancelled.set()

    def close(self, timeout=5):
        self.stop()
        with self._condition:
            if self._closing:
                self._condition.wait_for(lambda:self._cleanup_errors is not None)
                return list(self._cleanup_errors)
            self._closing = True
            drained = self._condition.wait_for(lambda:self._calls == self._threads.get(threading.get_ident(),0), timeout=timeout)
            self.closed = True
            releases, self._releases = self._releases[::-1], []
        errors = [] if drained else [ServiceError('TASK_DRAIN_TIMEOUT',f'Plugin tasks did not stop: {self.owner}')]
        for release in releases:
            try:
                release()
            except Exception as error:
                errors.append(error)
        with self._condition:
            self._cleanup_errors = tuple(errors)
            self._condition.notify_all()
        return list(errors)
