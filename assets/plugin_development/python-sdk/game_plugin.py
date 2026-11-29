"""Public helper for plugins owning one game extension and per-game options."""
from copy import deepcopy

from .contracts import ServiceError


class GameExtensionPlugin:
    extension_id = 'tools'
    engines: tuple[str, ...] = ()

    def activate(self, context):
        self.context = context
        self.extension = context.require('game.extensions')
        self.settings = context.require('settings')
        self.handle, self.hook_session = '', ''
        self.loaded_game_id = ''
        self.runtime, self.applied = {}, None
        self.reconcile_error = None
        context.defer(self.close)
        context.subscribe('game.extensions.changed', lambda _:self.reconcile())
        context.subscribe('game.extensions.event', self.receive)
        context.subscribe('settings.changed', lambda _:self.reconcile())
        context.subscribe('session.selected', lambda _:self.reconcile())
        context.provide(context.plugin_id+'.control', {'status':lambda _:self.status(), 'configure':self.configure})
        self.register_services(context)
        self.reconcile()

    def register_services(self, context):
        pass

    def configuration(self):
        return self.context.config.get()

    def options(self, values):
        return values

    def payload(self, game_id, config):
        return {'options':self.options(config.get('games', {}).get(game_id, {}))}

    def update(self, game_id, transform):
        self.context.config.for_game(game_id).update(transform)

    def reconcile(self):
        self.reconcile_error = None
        try:
            self._reconcile()
        except ServiceError as error:
            # A game connection failure must leave the settings UI available.
            self.reconcile_error = error

    def _reconcile(self):
        state = self.extension.call('snapshot', {})
        game = state['game'] or {}
        if self.hook_session != state['session_id'] or state['connection'] != 'ready' or self.loaded_game_id != game.get('cache_id'):
            self.handle, self.hook_session, self.applied, self.runtime = '', '', None, {}
        if game.get('engine') not in self.engines or state['connection'] != 'ready': return
        if not self.handle:
            self.handle = self.extension.call('load', {'extension_id':self.extension_id,'game_id':game['cache_id']})['handle']
            self.hook_session = state['session_id']
            self.loaded_game_id = game['cache_id']
        payload = self.payload(game['cache_id'], self.configuration())
        if payload != self.applied:
            self.runtime = self.extension.call('call', {'handle':self.handle,'method':'configure','params':payload}) or {}
            self.applied = payload

    def status(self):
        if self.reconcile_error is not None:
            raise self.reconcile_error
        state = self.extension.call('snapshot', {})
        game = state['game'] or {}
        return {**state,'supported':game.get('engine') in self.engines,
            'options':self.options(self.configuration().get('games', {}).get(game.get('cache_id',''), {})),
            'runtime':self.runtime if state['connection'] == 'ready' and self.hook_session == state['session_id'] else {},
            'applied':bool(state['connection'] == 'ready' and self.hook_session == state['session_id'] and self.handle and self.applied is not None)}

    def configure(self, params):
        game = self.extension.call('snapshot', {})['game'] or {}
        if game.get('cache_id') != params['game_id']: raise ServiceError('STALE_SCOPE','The selected game changed')
        if game.get('engine') not in self.engines: raise ServiceError('UNSUPPORTED_ENGINE','Select a supported game')
        self.update(params['game_id'], lambda old:self.options({**old, **params['options']}))
        self.reconcile()
        return self.status()

    def receive(self, event):
        if event['plugin_id'] != self.context.plugin_id or event['handle'] != self.handle: return
        state = self.extension.call('snapshot', {})
        if state['session_id'] != self.hook_session or (state['game'] or {}).get('cache_id') != self.loaded_game_id: return
        self.on_game_event(event['name'], event['payload'])

    def on_game_event(self, name, payload):
        pass

    def close(self):
        if not self.handle: return
        handle, self.handle = self.handle, ''
        try:
            result = self.extension.call('unload', {'handle':handle})
        except ServiceError as error:
            if error.code != 'RESOURCE_EXPIRED': raise
        else:
            self.on_closed(result)

    def on_closed(self, result):
        pass
