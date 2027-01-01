"""Host integration for the independently enabled official feature policy."""
from copy import deepcopy
import math
import threading
import time
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.feature_access import feature_cleanup
from plugin_runtime.feature_packages import BUILTIN_CHANNEL_ID, FEATURE_OWNERS


_CREDENTIAL_FIELDS = (
    'builtin_api_key', 'builtin_key_info', 'builtin_plus_trial_api_key',
    'builtin_plus_trial_hwid', 'builtin_plus_trial_info',
)
_UNAVAILABLE = object()


def install(runtime, config, configuration=None):
    previous_access = {}
    access_lock = threading.RLock()
    cached_identity, cached_policy = None, _UNAVAILABLE
    retry_at, expires_at = 0, 0
    checking, closed = False, False
    renewal = None
    revision = 0

    def identity():
        provider = runtime.selected.get('membership.features')
        scope = runtime.scopes.get(provider)
        state = runtime.states.get(provider) if provider else ''
        return (provider, scope.generation if scope else 0, state, revision,
                *(config.get(key) for key in _CREDENTIAL_FIELDS))

    def read_policy(values):
        provider = runtime.selected.get('membership.features')
        # The official channel owns policy trust, including explicit offline policy.
        if provider != BUILTIN_CHANNEL_ID or runtime.states.get(provider) != 'ready':
            raise ServiceError('FEATURE_UNAVAILABLE', 'Feature verification is unavailable')
        policy = runtime.call('kernel.gateway', 'membership.features', 'status', {})
        if not isinstance(policy, dict) or type(policy.get('enforced')) is not bool:
            raise ServiceError('FEATURE_UNAVAILABLE', 'Invalid feature policy status')
        if policy['enforced'] is False:
            return None
        result = runtime.call('kernel.gateway', 'membership.features', 'check', {'config':values})
        if (not isinstance(result, dict) or result.get('enforced') is not True
                or not isinstance(result.get('features'), (list, tuple))
                or not all(isinstance(feature, str) for feature in result['features'])
                or not isinstance(result.get('plan'), str)
                or not isinstance(result.get('required_plans'), dict)
                or not all(isinstance(key, str) and isinstance(value, str)
                           for key, value in result['required_plans'].items())
                or type(result.get('valid_for')) not in (int, float)
                or not math.isfinite(result['valid_for']) or result['valid_for'] <= 0):
            raise ServiceError('FEATURE_UNAVAILABLE', 'Invalid feature policy response')
        return result

    def require_feature(service, result):
        if result is _UNAVAILABLE:
            raise ServiceError('FEATURE_UNAVAILABLE', 'Feature verification is unavailable', {'service':service})
        if result is not None and (not result['enforced'] or service not in result['features']):
            raise ServiceError('MEMBERSHIP_REQUIRED', 'A membership is required for this feature',
                               {'service':service, 'plan':result['plan'], 'required_tier':result['required_plans'].get(service, '')})

    def check_feature(service):
        nonlocal revision
        with access_lock:
            request_identity = deepcopy(identity())
            requested = cached_identity
        started = time.monotonic()
        try:
            result = read_policy(config)
        except ServiceError as error:
            if error.code == 'CANCELLED':
                raise
            result = _UNAVAILABLE
        except Exception:
            result = _UNAVAILABLE
        with access_lock:
            if request_identity != identity():
                raise ServiceError('CANCELLED', 'Feature identity changed during verification')
        if requested is not None and (result is _UNAVAILABLE or
                result is not None and service not in result['features']):
            # A direct check can see revocation before the discovery timer.
            # Retire any older in-flight check before notifying subscribers.
            changed = False
            with access_lock:
                if (requested == cached_identity == identity() and cached_policy is not _UNAVAILABLE
                        and (cached_policy is None or service in cached_policy['features'])):
                    revision += 1
                    until = 0 if result is _UNAVAILABLE else started + result.get('valid_for', 0)
                    store_policy(deepcopy(identity()), result if time.monotonic() < until else _UNAVAILABLE, until)
                    changed = True
            if changed:
                access()
        require_feature(service, result)

    def require_local_feature(service):
        refresh()
        policy = local_policy()
        if policy is _UNAVAILABLE:
            # Publish unavailability before renewal completes so ready game
            # witnesses are replayed when the provider becomes usable again.
            access()
            policy = local_policy()
        require_feature(service, policy)

    def authorize(service, method, params):
        if service not in FEATURE_OWNERS or runtime.selected.get(service) != FEATURE_OWNERS[service]:
            return
        # Cleanup, cancellation and restoration must never require a subscription.
        if method == 'access':
            require_local_feature(service)
        elif not feature_cleanup(service, method, params):
            check_feature(service)

    def authorize_plugin_enable(owner):
        for service, feature_owner in FEATURE_OWNERS.items():
            if owner == feature_owner:
                require_local_feature(service)
                return

    def local_policy():
        with access_lock:
            if identity() == cached_identity and time.monotonic() < expires_at:
                return cached_policy
        return _UNAVAILABLE

    def store_policy(requested, result, valid_until):
        nonlocal cached_identity, cached_policy, retry_at, expires_at, renewal
        cached_identity, cached_policy = requested, result
        expires_at = valid_until
        now = time.monotonic()
        retry_at = valid_until if result is not _UNAVAILABLE else now + 30
        if renewal:
            renewal.cancel()
            renewal = None
        # Renew discovery before the hard deadline. Keep the authority's
        # exact expiry even if the worker is late or cannot verify.
        if result is not _UNAVAILABLE and result is not None and valid_until - now > 2:
            retry_at -= min(40, (valid_until - now) / 2)
            renewal = threading.Timer(retry_at - now, refresh)
            renewal.daemon = True
            renewal.start()

    def verify(requested, values):
        nonlocal checking
        started = time.monotonic()
        result, valid_until = _UNAVAILABLE, 0
        try:
            response = read_policy(values)
            # A disabled policy has no lease. Reuse that result only while the
            # provider generation and credentials still match. Signed grants
            # retain the authority's expiry, including the round trip.
            valid_until = float('inf') if response is None else started + response.get('valid_for', 0)
            if time.monotonic() < valid_until:
                result = response
        except Exception:
            pass  # Missing methods, worker failures and invalid responses fail closed.
        with access_lock:
            checking = False
            if closed:
                return
            if requested == identity():
                store_policy(requested, result, valid_until)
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
        if runtime.states.get('kernel.gateway') != 'ready':
            return
        provider = runtime.selected.get('membership.features')
        if provider != BUILTIN_CHANNEL_ID or runtime.states.get(provider) != 'ready':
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
        refresh()
        transitions = []
        with access_lock:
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
                was_allowed = previous_access.get(owner, False)
                previous_access[owner] = allowed
                if was_allowed != allowed:
                    transitions.append((feature, allowed))
        # Provider callbacks may re-enter authorization or wait on another service.
        for feature, allowed in transitions:
            providers = runtime.providers(None, feature, check_access=False) if allowed else []
            runtime.emit('kernel.resources', 'services.providers_changed',
                         {'service':feature, 'providers':providers})
        return result

    def on_config(event):
        nonlocal revision
        if any(key in event['fields'] for key in _CREDENTIAL_FIELDS):
            # A -> B -> A must also retire A's outstanding verification.
            with access_lock:
                revision += 1
            access()

    def recheck():
        nonlocal revision
        with access_lock:
            revision += 1
        refresh()

    def close():
        nonlocal closed
        with access_lock:
            closed = True
            if renewal:
                renewal.cancel()
        if unsubscribe:
            unsubscribe()

    unsubscribe = configuration.subscribe(on_config) if configuration else None
    runtime.authorize_feature = authorize
    runtime.authorize_plugin_enable = authorize_plugin_enable
    runtime.feature_access = access
    runtime.recheck_feature_access = recheck
    return close
