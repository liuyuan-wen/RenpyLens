"""Thin client of the public native channel service, including standalone scripts.

Application calls always use their existing registry and generation. They never
fall back to an independent worker when a plugin is disabled or has failed.
"""
import atexit
from concurrent.futures import CancelledError
import threading
import time
import secrets

from renpylens_sdk.contracts import ServiceError
from core.native_service import NativeServiceSession
from plugin_runtime.feature_packages import BUILTIN_CHANNEL_ID as PLUGIN_ID
from plugin_runtime.source_packages import native_package_directory

_standalone = None
_standalone_lock = threading.RLock()


class StandaloneChannel(NativeServiceSession):
    """Explicit SDK composition for diagnostics/scripts without ApplicationCore."""
    def __init__(self, plugin_dir=None):
        super().__init__(plugin_dir or native_package_directory(PLUGIN_ID),
            'builtin.channel','channel.standalone',config={'api_timeout_seconds':120},
            unavailable_code='BUILTIN_UNAVAILABLE')


def close_standalone():
    global _standalone
    with _standalone_lock:
        session,_standalone = _standalone,None
    if session:
        session.close()


atexit.register(close_standalone)


def service(*, channel=None, registry=None, settings=None):
    global _standalone
    if channel is not None:
        return channel
    if settings is not None and hasattr(settings, 'builtin_channel'):
        if settings.builtin_channel is None:
            raise ServiceError('BUILTIN_UNAVAILABLE','No built-in channel was bound to this application caller')
        return settings.builtin_channel
    if registry is not None or settings is not None:
        registry = registry or getattr(settings,'plugin_registry',None)
        if registry is not None and registry.runtime is not None:
            raise ServiceError('BUILTIN_UNAVAILABLE','Application callers must bind the public built-in channel service')
    with _standalone_lock:
        if _standalone is None:
            _standalone = StandaloneChannel()
        return _standalone.service


def operation(channel, method, params=None, *, client='', cancel=None, on_chunk=None, on_event=None):
    identity = secrets.token_urlsafe(24)
    request = {'method':method,'params':params or {},'operation':identity}
    if client:
        request['client'] = client
    finished = False
    started = time.perf_counter()
    polling = callbacks = longest_poll = 0.0
    chunks = 0
    try:
        channel.call('operation.start',request,cancel=cancel)
        while True:
            if cancel is not None and cancel.is_set():
                raise CancelledError('Built-in channel operation cancelled')
            # Poll only drains a bounded chunk queue. Dispatch after the call
            # releases the worker lock and service call context: display
            # listeners may need this same channel for feature verification.
            updates = []
            before_poll = time.perf_counter()
            result = channel.call('operation.poll',{'operation':identity},cancel=cancel,
                on_progress=updates.append if on_chunk or on_event else None)
            polled = time.perf_counter()
            polling += polled-before_poll
            longest_poll = max(longest_poll,polled-before_poll)
            for event in updates:
                if cancel is not None and cancel.is_set():
                    raise CancelledError('Built-in channel operation cancelled')
                if on_chunk and 'text' in event:
                    chunks += 1
                    on_chunk(event['text'])
                if on_event:
                    on_event(event)
            callbacks += time.perf_counter()-polled
            if cancel is not None and cancel.is_set():
                raise CancelledError('Built-in channel operation cancelled')
            if result['done']:
                finished = True
                if result['error']:
                    failure = result['error']
                    if failure['code'] == 'CANCELLED':
                        raise CancelledError(failure['message'])
                    raise ServiceError(failure['code'],failure['message'],failure.get('details'))
                value = result['result']
                if method == 'infer' and on_chunk and isinstance(value,dict) and 'timing' in value:
                    value = {**value,'timing':{**value['timing'],
                        'host_operation_ms':round((time.perf_counter()-started)*1000),
                        'host_poll_ms':round(polling*1000),'host_longest_poll_ms':round(longest_poll*1000),
                        'host_stream_callback_ms':round(callbacks*1000),'host_stream_chunks':chunks}}
                return value
            if updates:
                continue
            if cancel is not None and hasattr(cancel,'wait'):
                cancel.wait(.01)
            else:
                time.sleep(.01)
    except ServiceError as error:
        if error.code == 'CANCELLED':
            raise CancelledError(error.message) from error
        raise
    finally:
        if not finished:
            try:
                channel.call('operation.cancel',{'operation':identity})
            except ServiceError as error:
                if error.code not in ('RESOURCE_EXPIRED','PLUGIN_STOPPED','SERVICE_UNAVAILABLE'):
                    raise
