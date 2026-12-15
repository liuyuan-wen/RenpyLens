"""Compatibility entries and optimistic settings writes for the native channel.

HWID, credential selection, provisioning and metadata rules belong to the binary.
The host applies only its returned patch with the public settings revision.
"""
from concurrent.futures import CancelledError
from copy import deepcopy
import time

from core import logging as journal
from core.builtin_channel import service, operation
from i18n import tr
from renpylens_sdk.contracts import ServiceError


def daily_quota_status(settings, config=None):
    """Read the effective credential without acquiring or refreshing a key."""
    from config import is_official_builtin_url
    from datetime import datetime
    config = config or settings.values
    empty = dict(blocked=False,checking=False,current_limit=None,reset_at='',reset_local='',retry_after=0)
    if config.get('translation_engine') != 'builtin':return empty
    result = service(settings=settings).call('quota.status',dict(config=config,
        official=is_official_builtin_url(config.get('builtin_url'))))
    state = {key:result.get(key,default) for key,default in empty.items()}
    if state['reset_at']:
        local = datetime.fromisoformat(state['reset_at']).astimezone()
        offset = local.strftime('%z')
        state['reset_local'] = local.strftime('%Y-%m-%d %H:%M')+' (UTC'+offset[:3]+':'+offset[3:]+')'
    return state


def require_daily_quota(state):
    if state.get('blocked'):
        from request_policy import RateLimitError
        raise RateLimitError.from_details(dict(state,limit_type='daily_tokens',local_block=True))


def watch_daily_quota(context, callback):
    """Private projection shared by official consumers, including reactivation."""
    received = [False]
    def changed(state):
        received[0] = True
        callback(state)
    context.subscribe('translation.daily_quota.changed',changed)
    def initial(task):
        try:state=context.require('translation').call('translation.daily_quota.status',{})
        except ServiceError:return
        task.check_cancelled()
        if not received[0]:callback(state)
    context.spawn(initial,name='daily-quota-initial')


def _snapshot(settings):
    if hasattr(settings,'configuration'):
        return settings.configuration.snapshot()
    return settings.service.call('settings.get')


def _access(settings, method, config=None, **arguments):
    captured = deepcopy(settings.values if config is None else config)
    channel = service(settings=settings)
    retry = False
    while True:
        snapshot = _snapshot(settings)
        try:
            result = operation(channel, method, {
                'config': captured, 'current': snapshot['values'], 'retry': retry, **arguments})
        except ServiceError as error:
            if error.code in ('TRIAL_UNAVAILABLE','METADATA_UNAVAILABLE'):
                key = 'membership.trial_error' if error.code == 'TRIAL_UNAVAILABLE' else 'membership.refresh_error'
                raise RuntimeError(str(tr(key))) from error
            raise
        if not result['patch']:
            return result,snapshot
        try:
            committed = settings.patch(result['patch'],expected_revision=snapshot['revision'])
            return result,committed
        except ServiceError as error:
            if error.code != 'CONFIG_CONFLICT':
                raise
            retry = True
            # A fresh native computation owns all credential/metadata decisions.


@journal.operation('services','service.trial')
def request_trial(settings):
    return _access(settings,'access.trial')[1]


@journal.operation('services','service.plus_trial')
def request_plus_trial(settings):
    return {'status': _claim_plus_trial(settings)}


def auto_plus_eligible(config):
    return config['translation_engine'] == 'builtin' and not config['builtin_api_key'].strip()


def request_auto_plus_trial(settings, *, cancel):
    try:
        _claim_plus_trial(settings, automatic=True, cancel=cancel)
    except (ServiceError, CancelledError):
        return


def _claim_plus_trial(settings, *, automatic=False, cancel=None):
    config = _snapshot(settings)['values']
    if automatic and (cancel.is_set() or not auto_plus_eligible(config)):
        return 'failed'
    previous_key = config['builtin_api_key'].strip()
    result = operation(service(settings=settings), 'access.plus_trial',
                       {'config': config, 'auto_fill': not previous_key}, cancel=cancel)
    if result['status'] != 'success':
        return result['status']
    patch = result['patch']
    if not previous_key and not patch.get('builtin_api_key'):
        return 'failed'
    while cancel is None or not cancel.is_set():
        snapshot = _snapshot(settings)
        current = snapshot['values']
        if time.time() >= result['expires_at']:
            break
        current_key = current['builtin_api_key'].strip()
        if current_key != previous_key:
            # An overlapping claim may already have saved the same trial.
            if current_key == patch.get('builtin_api_key') == current.get('builtin_plus_trial_api_key'):
                return 'success'
            break
        if automatic and not auto_plus_eligible(current):
            break
        try:
            settings.patch(patch, expected_revision=snapshot['revision'])
            return 'success'
        except ServiceError as error:
            if error.code != 'CONFIG_CONFLICT':
                raise
    return 'failed'


@journal.operation('services','service.expiry')
def refresh_key_info(settings):
    return _access(settings,'access.refresh')[0]['info']


def refresh_expiry(settings):
    return {'expiry':_access(settings,'access.expiry')[0]['expiry']}


def resolve_builtin_key(settings, config=None):
    return resolve_builtin_credential(settings, config)['key']


def resolve_builtin_credential(settings, config=None, *, rejected_key=None):
    return _access(settings, 'access.resolve', config, rejected_key=rejected_key)[0]


def ensure_builtin_access(settings, set_status):
    if settings.values['translation_engine'] != 'builtin':
        return
    pending = not service(settings=settings).call('effective',{'config':settings.values})
    if pending:
        set_status('membership.trial_pending')
    try:
        resolve_builtin_key(settings)
    except Exception:
        set_status('membership.trial_error')
        raise
    if pending:
        set_status('membership.trial_success')
