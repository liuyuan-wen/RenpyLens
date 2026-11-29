"""Host integration for the independently enabled official feature policy."""
from copy import deepcopy
import os
import threading
import time
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.feature_access import feature_cleanup
from plugin_runtime.feature_packages import FEATURE_OWNERS


_CREDENTIAL_FIELDS = (
    'builtin_api_key', 'builtin_key_info', 'builtin_plus_trial_api_key',
    'builtin_plus_trial_hwid', 'builtin_plus_trial_info',
)
_UNAVAILABLE = object()


def install(runtime, config, configuration=None):
    previous_access = {}
    access_lock = threading.Lock()
    cached_identity, cached_policy = None, _UNAVAILABLE
    retry_at, expires_at = 0, 0
    checking, closed = False, False
    revision = 0

    def legacy():
        return ('membership.features' not in runtime.selected
                and os.getenv('RENPYLENS_FEATURE_POLICY', '') != 'features_v1')

    def identity():
        provider = runtime.selected.get('membership.features')
        scope = runtime.scopes.get(provider)
        return (provider, scope.generation if scope else 0, revision,
                *(config.get(key) for key in _CREDENTIAL_FIELDS))

    def read_policy(values):
        policy = runtime.call('kernel.gateway', 'membership.features', 'status', {})
        if not policy['enforced']:
            if os.getenv('RENPYLENS_FEATURE_POLICY', '') == 'features_v1':
                raise ServiceError('FEATURE_UNAVAILABLE', 'The native feature policy is not enabled')
            return None
        return runtime.call('kernel.gateway', 'membership.features', 'check', {'config':values})

    def require_feature(service, result):
        if result is _UNAVAILABLE:
            raise ServiceError('FEATURE_UNAVAILABLE', 'Feature verification is unavailable', {'service':service})
        if result is not None and (not result['enforced'] or service not in result['features']):
            raise ServiceError('MEMBERSHIP_REQUIRED', 'A membership is required for this feature',
                               {'service':service, 'plan':result['plan'], 'required_tier':result['required_plans'].get(service, '')})

    def check_feature(service):
        if legacy():
            return  # Unchanged legacy artifacts have no feature-policy service.
        try:
            result = read_policy(config)
        except ServiceError as error:
            raise ServiceError('FEATURE_UNAVAILABLE', 'Feature verification is unavailable', {'service':service}) from error
        require_feature(service, result)

    def authorize(service, method, params):
        if service not in FEATURE_OWNERS or runtime.selected.get(service) != FEATURE_OWNERS[service]:
            return
        # Cleanup, cancellation and restoration must never require a subscription.
        if method == 'access':
            if not legacy():
                require_feature(service, local_policy())
        elif not feature_cleanup(service, method, params):
            check_feature(service)

    def authorize_plugin_enable(owner):
        for service, feature_owner in FEATURE_OWNERS.items():
            if owner == feature_owner:
                if not legacy():
                    require_feature(service, local_policy())
                return

    def local_policy():
        with access_lock:
            if identity() == cached_identity and time.monotonic() < expires_at:
                return cached_policy
        return _UNAVAILABLE

    def verify(requested, values):
        nonlocal cached_identity, cached_policy, retry_at, expires_at, checking
        started = time.monotonic()
        result, valid_until = _UNAVAILABLE, 0
        try:
            response = read_policy(values)
            # The authority supplies the remaining verified lease. Allow for
            # the entire round trip before using it to authorize a toggle.
            valid_until = started + (60 if response is None else response.get('valid_for', 0))
            if time.monotonic() < valid_until:
                result = response
        except ServiceError:
            pass  # The worker logs the verification error; the snapshot fails closed.
        with access_lock:
            checking = False
            if closed:
                return
            if requested == identity():
                cached_identity, cached_policy = requested, result
                expires_at = valid_until
                retry_at = valid_until if result is not _UNAVAILABLE else time.monotonic() + 30
            else:
                requested = None
        if requested is None:
            refresh()
            return
        access()
        owner = requested[0]
        scope = runtime.scopes.get(owner)
        if scope and scope.generation == requested[1]:
            runtime.publish('plugins.lifecycle', {'plugin_id':owner, 'generation':scope.generation,
                'state':runtime.states[owner], 'error':runtime.errors.get(owner, '')})

    def refresh():
        if legacy() or runtime.states.get('kernel.gateway') != 'ready':
            return
        nonlocal checking
        with access_lock:
            requested = deepcopy(identity())
            if closed or checking or (requested == cached_identity and time.monotonic() < retry_at):
                return
            checking = True
            values = deepcopy(config)
        threading.Thread(target=verify, args=(requested, values), daemon=True,
                         name='feature-verification').start()

    def access():
        if legacy():
            return {}
        refresh()
        policy = local_policy()
        result = {}
        for feature, owner in FEATURE_OWNERS.items():
            # Entitlement is independent of whether this provider is running.
            reason, tier = '', ''
            try:
                require_feature(feature, policy)
            except ServiceError as error:
                reason, tier = error.code, error.details.get('required_tier', '')
            allowed = not reason
            result[owner] = {'allowed':allowed, 'reason':reason, 'required_tier':tier}
            with access_lock:
                was_allowed = previous_access.get(owner, False)
                previous_access[owner] = allowed
            if was_allowed != allowed:
                # Reuse provider lifecycle notifications: policy clients cancel old
                # work, clear temporary failures and the presentation facade restores.
                runtime.emit('kernel.resources', 'services.providers_changed',
                             {'service':feature, 'providers':runtime.providers(None,feature,check_access=False) if allowed else []})
        return result

    def on_config(event):
        if any(key in event['fields'] for key in _CREDENTIAL_FIELDS):
            refresh()

    def recheck():
        nonlocal revision
        with access_lock:
            revision += 1
        refresh()

    def close():
        nonlocal closed
        with access_lock:
            closed = True
        if unsubscribe:
            unsubscribe()

    unsubscribe = configuration.subscribe(on_config) if configuration else None
    runtime.authorize_feature = authorize
    runtime.authorize_plugin_enable = authorize_plugin_enable
    runtime.feature_access = access
    runtime.recheck_feature_access = recheck
    return close
