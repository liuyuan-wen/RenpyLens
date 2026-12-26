"""The kernel's single writer for config.json and its committed revisions."""
from collections import deque
from concurrent.futures import Future
from copy import deepcopy
from threading import RLock
from contextvars import ContextVar
from renpylens_sdk.contracts import call_identity

from renpylens_sdk.contracts import ServiceError, json_value
from .diagnostics import diagnostics


KERNEL_FIELDS = frozenset({'plugin_service_bindings', 'plugin_pending_bindings', 'plugin_binding_error'})


# Delegation contains only fields verified at the trusted settings entry.
PROTECTED_AUTHORIZATION_SETTINGS = frozenset({
    'plugin_development_enabled', 'allow_local_plugin_install', 'agent_access_enabled',
    'agent_control_enabled', 'agent_control_consent_version'})
_authorization_settings_authorized = ContextVar('authorization_settings_authorized', default=frozenset())


def require_authorization_settings_authority(fields):
    protected = PROTECTED_AUTHORIZATION_SETTINGS.intersection(fields)
    if not protected:
        return
    identity = call_identity.get()
    if identity is None or not (identity.plugin_id == 'kernel.gateway' or
            identity.plugin_id == 'renpylens.settings' and
            protected <= _authorization_settings_authorized.get()):
        raise ServiceError('PERMISSION_DENIED', 'Only trusted host settings may change authorization')
    # SettingsService forwards the derived version to the store in the same patch.
    if 'agent_control_consent_version' in protected:
        version = fields['agent_control_consent_version']
        if ('agent_control_enabled' not in fields or type(version) is not int
                or version != (2 if fields['agent_control_enabled'] is True else 0)):
            raise ServiceError('INVALID_ARGUMENT', 'Control consent is managed by the host')
        protected = protected - {'agent_control_consent_version'}
    if any(type(fields[key]) is not bool for key in protected):
        raise ServiceError('INVALID_ARGUMENT', 'Authorization settings must be boolean')


def authorization_patch(values, fields):
    """Validate against the current revision and clear dependent permission atomically."""
    fields = dict(fields)
    for parent, child, message in (
        ('agent_access_enabled', 'agent_control_enabled', 'Game controls require external AI access'),
        ('plugin_development_enabled', 'allow_local_plugin_install', 'Installation requires Local Plugin Development'),
    ):
        if fields.get(child) is True and fields.get(parent, values.get(parent)) is not True:
            raise ServiceError('INVALID_ARGUMENT', message)
        if fields.get(parent) is False or (fields.get(parent) is True and values.get(parent) is not True
                                           and child not in fields and values.get(child) is True):
            fields[child] = False
    if 'agent_control_enabled' in fields:
        fields['agent_control_consent_version'] = 2 if fields['agent_control_enabled'] else 0
    return fields


# Compatibility for existing internal M1 callers.
require_install_setting_authority = require_authorization_settings_authority


class ConfigurationStore:
    def __init__(self, values, persist):
        self._values = deepcopy(values)
        self._persist = persist
        self._revision = 0
        self._lock = RLock()
        self._subscribers = []
        self._notifications = deque()
        self._notifying = False
        self._writing = None

    def snapshot(self):
        with self._lock:
            values, revision = self._values, self._revision
        return {'values':deepcopy(values), 'revision':revision}

    def commit(self, fields, *, expected_revision, kernel=False):
        fields = json_value(fields)
        require_authorization_settings_authority(fields)
        if not kernel and KERNEL_FIELDS.intersection(fields):
            raise ServiceError('CONFIG_READ_ONLY', 'Service bindings are managed by the kernel')
        while True:
            with self._lock:
                values, revision = self._values, self._revision
                fields = authorization_patch(values, fields)
                if expected_revision != revision:
                    raise ServiceError('CONFIG_CONFLICT', 'Configuration has changed; read a new snapshot',
                                       {'expected_revision':expected_revision, 'revision':revision})
                changes = {key:value for key,value in fields.items() if key not in values or value != values[key]}
                if not changes:
                    break
                if self._writing is None:
                    written = Future()
                    self._writing = (changes, written)
                    break
                in_flight, written = self._writing
                same_write = changes == in_flight
            if same_write:
                values, revision = written.result()
                return {'values':deepcopy(values), 'revision':revision}
            # A different write retains compare-and-swap semantics. If the
            # writer fails, the original committed revision is still usable.
            written.exception()
        if not changes:
            return {'values':deepcopy(values), 'revision':revision}

        candidate = {**values, **changes}
        try:
            self._persist(deepcopy(candidate))
        except BaseException as error:
            with self._lock:
                self._writing = None
                written.set_exception(error)
            raise
        with self._lock:
            self._values = candidate
            self._revision = revision + 1
            self._writing = None
            written.set_result((candidate, self._revision))
            self._notifications.append(({'fields':changes, 'revision':self._revision}, tuple(self._subscribers)))
            notify = not self._notifying
            self._notifying = True
        if notify:
            self._notify()
        return {'values':deepcopy(candidate), 'revision':revision + 1}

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
