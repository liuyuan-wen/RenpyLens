"""Host-owned transport and resources for manifest-declared game extensions."""
from pathlib import Path
import os
import secrets
import shutil
import tempfile
import threading
import time

from renpylens_sdk.contracts import ServiceError, call_identity, call_cancelled
from renpylens_sdk.game_extensions import extension_resources


class GameExtensions:
    RESPONSE_TIMEOUT = 5

    def __init__(self, context, registry, config):
        self.context, self.registry, self.config = context, registry, config
        self.session = context.require('session')
        self.lock = threading.RLock()
        self.connection, self.session_id, self.runtime_session = 'disconnected', '', ''
        self.extension_session = ''
        self.handles, self.pending = {}, {}

    def snapshot(self, _=None):
        game = self.session.call('snapshot', {}).get('target')
        with self.lock:
            session = self.session_id + ':' + self.extension_session if self.extension_session else self.session_id
            return {'game':game, 'connection':self.connection, 'session_id':session}

    def changed(self):
        self.context.emit('game.extensions.changed', self.snapshot())

    def receive(self, payload):
        message = payload['message']
        kind, session_id = message.get('type'), message.get('session_id', '')
        extension_session = message.get('game_extensions_session', '')
        token = (session_id, extension_session)
        if kind == 'hook_ready':
            game = self.session.call('snapshot', {}).get('target') or {}
            if game.get('engine') == 'renpy':
                actual = message.get('game_dir')
                if not actual or os.path.normcase(os.path.realpath(actual)) != os.path.normcase(os.path.realpath(game['content_dir'])):
                    return
            elif session_id != self.session.call('snapshot', {}).get('session_id'):
                return
            runtime_session = self.runtime_session
            if self.session_id and (self.session_id, self.extension_session) != token:
                self.invalidate()
            with self.lock:
                self.session_id = session_id
                self.extension_session = extension_session
                if runtime_session == token: self.runtime_session = token
                if message.get('game_extensions') != 1:
                    self.connection = 'legacy'
                elif game.get('engine') != 'renpy' or self.runtime_session == token or self.connection == 'ready':
                    self.connection = 'ready'
                else:
                    self.connection = 'disconnected'
            self.changed()
        elif kind == 'runtime_ready':
            with self.lock:
                self.runtime_session = token
                if token != (self.session_id, self.extension_session) or self.connection == 'legacy': return
                self.connection = 'ready'
            self.changed()
        elif kind in ('game_extension_result', 'game_extension_event'):
            # Resolve acknowledgements here, before any serialized external
            # worker sees the notification. Never wait while holding this lock.
            with self.lock:
                if not self.session_id or token != (self.session_id, self.extension_session): return
                handle = message.get('handle')
                entry = self.handles.get(handle)
                if entry is None: return
                if kind == 'game_extension_result':
                    pending = self.pending.get(message.get('request_id'))
                    if pending and pending['handle'] == handle:
                        entry['sequence'] = max(entry.get('sequence', -1), message.get('event_seq', 0))
                        pending['message'] = message
                        pending['event'].set()
                    return
                if message.get('event_seq', 0) <= entry.get('sequence', -1): return
                entry['sequence'] = message.get('event_seq', 0)
                owner = entry['owner']
                scope = self.context.runtime.scopes.get(owner.plugin_id)
                if not scope or scope.generation != owner.generation or scope.cancelled.is_set(): return
            self.context.emit('game.extensions.event', {'plugin_id':owner.plugin_id,'handle':handle,
                'name':message['name'],'payload':message.get('payload',{})})

    def invalidate(self, _=None):
        with self.lock:
            self.connection, self.session_id, self.runtime_session = 'disconnected', '', ''
            self.extension_session = ''
            entries, self.handles = list(self.handles.values()), {}
            for pending in self.pending.values():
                pending['message'] = {'error':{'code':'STALE_SCOPE','message':'The game session ended'}}
                pending['event'].set()
        for entry in entries: shutil.rmtree(entry['directory'])
        self.changed()

    def _entry(self, handle):
        with self.lock: entry = self.handles.get(handle)
        if entry is None: raise ServiceError('RESOURCE_EXPIRED', 'Game extension is no longer loaded')
        if entry['owner'] != call_identity.get():
            raise ServiceError('RESOURCE_OWNER', 'Game extension belongs to another plugin generation')
        return entry

    def _request(self, handle, operation, **values):
        with self.lock:
            session_id = self.session_id
            extension_session = self.extension_session
            entry = self.handles.get(handle)
            if entry is None or entry['session_id'] != session_id:
                raise ServiceError('STALE_SCOPE', 'The game session changed')
            if self.connection != 'ready':
                raise ServiceError('HOOK_UPDATE_REQUIRED' if self.connection == 'legacy' else 'HOOK_NOT_READY',
                    'Update the game Hook and restart the game' if self.connection == 'legacy' else 'Connect the game first')
            request_id = secrets.token_hex(16)
            pending = {'handle':handle,'event':threading.Event()}
            self.pending[request_id] = pending
        try:
            if operation == 'load': entry['loaded'] = True
            ok, error = self.session.call('control', {'command':'game_extension','payload':{
                'operation':operation,'handle':handle,'session_id':session_id,'request_id':request_id,
                'game_extensions_session':extension_session,
                'expires_at':time.time()+self.RESPONSE_TIMEOUT, **values}})
            if not ok: raise ServiceError('HOOK_DISCONNECTED', error or 'Cannot contact the game Hook')
            deadline, cancellation = time.monotonic()+self.RESPONSE_TIMEOUT, call_cancelled.get()
            while not pending['event'].wait(.05):
                if cancellation and cancellation.is_set(): raise ServiceError('CANCELLED','Game extension request cancelled')
                if time.monotonic() >= deadline: raise ServiceError('HOOK_TIMEOUT','The game did not acknowledge the operation')
            message = pending['message']
            if message.get('error'):
                failure = message['error']
                raise ServiceError(failure['code'], failure['message'], failure.get('details'))
            return message.get('result')
        finally:
            with self.lock: self.pending.pop(request_id, None)

    def load(self, params):
        owner = call_identity.get()
        manifest = self.registry.require(self.config, owner.plugin_id)
        extension = next((row for row in manifest.game_extensions if row['id'] == params['extension_id']), None)
        if extension is None: raise ServiceError('UNDECLARED_EXTENSION','Game extension is not declared')
        game = self.snapshot()['game'] or {}
        if game.get('cache_id') != params['game_id']: raise ServiceError('STALE_SCOPE','The selected game changed')
        if game.get('engine') not in extension['engines']: raise ServiceError('UNSUPPORTED_ENGINE','This extension does not support the selected engine')
        root, entrypoint = extension_resources(manifest.path, extension)
        directory = Path(tempfile.mkdtemp(prefix='renpylens-game-extension-'))
        handle = secrets.token_urlsafe(24)
        entry = {'owner':owner,'directory':directory,'session_id':self.session_id,'loaded':False}
        with self.lock: self.handles[handle] = entry
        try:
            shutil.copytree(root, directory/'code', ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo'))
            # Host cleanup also covers workers that crash without deactivating.
            self.context.runtime.scopes[owner.plugin_id].defer(lambda:self._unload(handle), last=True)
            self._request(handle,'load',root=str(directory/'code'),entry=str(entrypoint.relative_to(root)))
            return {'handle':handle}
        except Exception as error:
            try: self._unload(handle)
            except Exception as cleanup:
                raise ServiceError('PLUGIN_CLEANUP',f'{error}; {cleanup}') from error
            raise

    def call(self, params):
        self._entry(params['handle'])
        return self._request(params['handle'],'call',method=params['method'],params=params['params'])

    def unload(self, params):
        self._entry(params['handle'])
        return self._unload(params['handle'])

    def _unload(self, handle):
        with self.lock: entry = self.handles.get(handle)
        if entry is None: return None
        if entry.get('cleanup_error'): raise entry['cleanup_error']
        try:
            result = self._request(handle,'unload') if entry['loaded'] else None
            shutil.rmtree(entry['directory'])
        except Exception as error:
            entry['cleanup_error'] = error
            raise
        with self.lock: self.handles.pop(handle, None)
        return result

    def close(self):
        errors = []
        for handle in list(self.handles):
            try: self._unload(handle)
            except Exception as error: errors.append(str(error))
        if errors: raise ServiceError('PLUGIN_CLEANUP','; '.join(errors))

    def handlers(self):
        return {'snapshot':self.snapshot,'load':self.load,'call':self.call,'unload':self.unload}
