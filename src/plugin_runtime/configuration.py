"""The kernel's single writer for config.json and its committed revisions."""
from collections import deque
from copy import deepcopy
from threading import RLock

from renpylens_sdk.contracts import ServiceError, json_value
from .diagnostics import diagnostics


KERNEL_FIELDS = frozenset({'plugin_service_bindings', 'plugin_pending_bindings', 'plugin_binding_error'})


class ConfigurationStore:
    def __init__(self, values, persist):
        self._values = deepcopy(values)
        self._persist = persist
        self._revision = 0
        self._lock = RLock()
        self._subscribers = []
        self._notifications = deque()
        self._notifying = False

    def snapshot(self):
        with self._lock:
            return {'values':deepcopy(self._values), 'revision':self._revision}

    def commit(self, fields, *, expected_revision, kernel=False):
        fields = json_value(fields)
        if not kernel and KERNEL_FIELDS.intersection(fields):
            raise ServiceError('CONFIG_READ_ONLY', 'Service bindings are managed by the kernel')
        with self._lock:
            if expected_revision != self._revision:
                raise ServiceError('CONFIG_CONFLICT', 'Configuration has changed; read a new snapshot',
                                   {'expected_revision':expected_revision, 'revision':self._revision})
            fields = {key:value for key,value in fields.items() if key not in self._values or value != self._values[key]}
            if not fields:
                return self.snapshot()
            candidate = {**self._values, **deepcopy(fields)}
            self._persist(deepcopy(candidate))
            self._values = candidate
            self._revision += 1
            result = self.snapshot()
            self._notifications.append(({'fields':fields, 'revision':self._revision}, tuple(self._subscribers)))
            notify = not self._notifying
            self._notifying = True
        if notify:
            self._notify()
        return result

    def _notify(self):
        # Deliver in commit order, without holding the persistence lock during
        # callbacks (which may make another commit or communicate with workers).
        while True:
            with self._lock:
                if not self._notifications:
                    self._notifying = False
                    return
                event, subscribers = self._notifications.popleft()
            for callback in subscribers:
                try:
                    callback(deepcopy(event))
                except Exception as error:
                    diagnostics.exception('settings', 'settings.notification_failed', error)

    def subscribe(self, callback):
        with self._lock:
            self._subscribers.append(callback)
        def release():
            with self._lock:
                if callback in self._subscribers:
                    self._subscribers.remove(callback)
        return release

    def handlers(self):
        return {'snapshot':lambda _:self.snapshot(),
                'commit':lambda p:self.commit(p['fields'], expected_revision=p['expected_revision'])}

    def call(self, method, params=None):
        """Use the same service messages in standalone component tests."""
        return self.handlers()[method](params or {})
