"""Own the optional overlay process through an injected native host factory."""
from core import logging as journal


class OverlayService:
    def __init__(self, *, config, factory, call, publish, game_context, refresh, disconnected):
        self.config = config
        self.factory = factory
        self.call = call
        self.publish = publish
        self.game_context = game_context
        self.refresh = refresh
        self.disconnected = disconnected
        self.process = None
        self.generation = 0
        self.closed = False

    def snapshot(self):
        process = self.process
        return {'available':bool(process), 'visible':bool(process and process.visible),
                'passthrough':bool(process and process.passthrough)}

    def ensure(self, *, refresh=True):
        if self.process and self.process.closed:
            self.process.close()
            self.process = None
        starting = self.process is None
        if starting:
            if self.factory is None:
                raise RuntimeError('This host does not provide an overlay')
            self.generation += 1
            generation = self.generation

            def event(payload):
                if generation == self.generation and not self.closed:
                    self.publish('overlay', payload)

            def disconnected(picking):
                if generation == self.generation and not self.closed:
                    self.disconnected(picking)

            self.process = self.factory(config=self.config, handle=self.call,
                                        on_visibility=event, on_disconnect=disconnected)
        self.sync_game_context()
        if starting and refresh:
            self.refresh()

    def sync_game_context(self):
        if self.process:
            self.process.notify('game', self.game_context())

    def toggle(self):
        self.ensure()
        return {'available': True, **self.process.command('toggle')}

    def interaction(self, passthrough):
        self.ensure()
        state = self.process.command('interaction', {'passthrough': passthrough})
        return {'passthrough': state['passthrough']}

    def show(self):
        self.ensure()
        return self.process.command('show')

    @journal.operation('desktop', 'overlay.reset')
    def reset(self):
        if self.process:
            self.process.notify('reset', {})

    def close(self):
        self.closed = True
        self.generation += 1
        if self.process:
            self.process.close()
