"""Own the optional overlay process through an injected native host factory."""
from concurrent.futures import Future
import threading

from core import logging as journal


# Presentation precedes game font warmup; all control state precedes the page.
_STARTUP_ORDER = {'reset_content':0, 'presentation':1, 'game':2, 'config':3, 'display':5}


class OverlayService:
    def __init__(self, *, config, factory, call, publish, game_context, refresh, disconnected,
                 initial_state=None, connected=None):
        self.config = config
        self.factory = factory
        self.call = call
        self.publish = publish
        self.game_context = game_context
        self.refresh = refresh
        self.disconnected = disconnected
        self.initial_state = initial_state
        self.connected = connected
        self.process = None
        self.generation = 0
        self.state = 'stopped'
        self.closed = False
        self._lock = threading.Lock()
        self._starting_future = None
        self._initializing = None
        self._cancel_start = threading.Event()
        self._reaped = threading.Event()
        self._reaped.set()
        self._pending = {}
        self._show_requested = False

    def snapshot(self):
        process = self.process
        return {'available':bool(process), 'visible':bool(process and process.visible),
                'passthrough':bool(process and process.passthrough)}

    def _acquire(self, *, show=False, refresh=True, game=None):
        with self._lock:
            if self.closed:
                return None
            ready = self.process if self.process is not None and not self.process.closed else None
            if ready is None:
                if self.factory is None:
                    raise RuntimeError('This host does not provide an overlay')
                if game is not None:
                    self._queue_game(game)
                self._show_requested |= show
                future = self._starting_future
                owner = future is None
                if owner:
                    future = self._starting_future = Future()
                    self.generation += 1
                    generation = self.generation
                    self.state = 'starting'
                    old, self.process = self.process, None
                    cached_before_start = self._pending.get('display')
        if ready is not None:
            ready.notify('game', game if game is not None else self.game_context())
            return ready
        if owner:
            args = (generation, future, old, refresh, cached_before_start)
            if show:
                threading.Thread(target=self._start, args=args, name='overlay-start', daemon=False).start()
            else:
                self._start(*args)
        return None if show else future.result()

    def _start(self, generation, future, old, refresh, cached_before_start):
        process = None
        registered = False
        error = None
        def visible(payload):
            if self.generation == generation:
                self.publish('overlay', payload)
        def disconnected(picking):
            if self.generation == generation:
                try:
                    self.disconnected(picking)
                finally:
                    self.discard_disconnected(generation)

        try:
            self._reaped.wait()
            if old is not None:
                old.close()
            if self.closed:
                return
            options = {}
            if getattr(self.factory, 'supports_start_cancellation', False) is True:
                options['cancel_start'] = self._cancel_start
            process = self.factory(config=self.config, handle=self.call, on_visibility=visible,
                                   on_disconnect=disconnected, **options)
            with self._lock:
                if self.closed:
                    return
                self._initializing = process
                registered = True
            initial = self.initial_state() if self.initial_state else {}
            with self._lock:
                if self.closed:
                    return
                for method, params in initial.items():
                    self._pending.setdefault(method, params)
                binding = self._pending.get('game')
            game = self.game_context()
            with self._lock:
                if binding is self._pending.get('game'):
                    self._queue_game(game)
                # A background cache commit may have updated the last page
                # before launch. A page received during startup is already live.
                needs_refresh = (refresh and self._pending.get('display') is cached_before_start
                                 and 'reset_content' not in self._pending)
            if needs_refresh and not self.closed:
                self.refresh()
            while True:
                with self._lock:
                    if self.generation != generation:
                        return
                    if self._pending:
                        # Apply binding and presentation before formatting the latest page.
                        method = min(self._pending, key=lambda key: _STARTUP_ORDER.get(key, 4))
                        params = self._pending.pop(method)
                    elif self._show_requested:
                        self._show_requested = False
                        method, params = 'show', {}
                    else:
                        if process.closed:
                            raise RuntimeError('Overlay disconnected during startup')
                        self.process = process
                        self._initializing = None
                        self.state = 'ready'
                        self._starting_future = None
                        break
                process.notify(method, params)
            # Ownership has passed to close(). No startup exception may close it twice.
            owned, process = process, None
            future.set_result(owned)
            if self.connected and self.generation == generation:
                self.connected()
        except Exception as exc:
            if not self.closed:
                error = exc
                journal.exception('desktop', 'overlay.start_failed', exc)
        finally:
            try:
                if registered and process is not None:
                    with self._lock:
                        if self._initializing is process:
                            self._initializing = None
                        else:
                            process = None  # close() already claimed it.
                if process is not None:
                    process.close()
            finally:
                with self._lock:
                    if self._starting_future is future:
                        self._starting_future = None
                        self.state = 'stopped' if self._reaped.is_set() else 'closing'
                        self._show_requested = False
                        self._pending.clear()
                if not future.done():
                    if error is None:
                        future.set_result(None)
                    else:
                        future.set_exception(error)

    def ensure(self, *, refresh=True):
        self._acquire(refresh=refresh)

    def _queue_game(self, game):
        previous = self._pending.get('game')
        if previous and any(previous.get(key) != game.get(key) for key in ('game_id', 'session_id')):
            self._pending.pop('display', None)
            self._show_requested = False
        self._pending['game'] = game

    def notify(self, method, params):
        with self._lock:
            if self.closed:
                return
            process = self.process
            if process is None or process.closed:
                if method == 'game':
                    self._queue_game(params)
                    return
                if method == 'reset_content':
                    self._pending.pop('display', None)
                    self._pending.pop('game', None)
                    self._show_requested = False
                if self.state == 'starting' or method == 'display':
                    if method == 'display':
                        previous = self._pending.get(method, {})
                        page, prior = params.get('visible_page'), previous.get('visible_page')
                        if page and prior and page[:2] == prior[:2]:
                            if page[2:] < prior[2:]:
                                return
                            observation = previous.get('diagnostic') or previous.get('_overlay_observation')
                            if observation and not params.get('diagnostic') and page[:3] == prior[:3]:
                                params = dict(params, _overlay_observation=observation)
                    self._pending.pop(method, None)
                    self._pending[method] = params
                return
        process.notify(method, params)

    def sync_game_context(self):
        self.notify('game', self.game_context())

    def discard_disconnected(self, generation=None):
        with self._lock:
            process = self.process
            if generation is not None and generation != self.generation:
                return
            if process is None or not process.closed:
                return
            self.process = None
            self.generation += 1
            self.state = 'closing'
            self._reaped.clear()
        try:
            process.close()
        finally:
            with self._lock:
                if self._starting_future is None:
                    self.state = 'stopped'
                self._reaped.set()

    def cancel_pending_show(self):
        with self._lock:
            self._show_requested = False
            self._pending.pop('display', None)

    def toggle(self):
        process = self._acquire()
        return {'available': True, **process.command('toggle')} if process else {'available':False, 'visible':False}

    def interaction(self, passthrough):
        process = self._acquire()
        if process is None:
            raise RuntimeError('Overlay has closed')
        return process.command('interaction', {'passthrough':passthrough})

    def show(self, *, wait=False):
        game = self.game_context()
        process = self._acquire(show=not wait, game=game)
        if process is None:
            return {'visible':False}
        if wait:
            return process.command('show')
        process.notify('show', {})
        return {'visible':process.visible}

    @journal.operation('desktop', 'overlay.reset')
    def reset(self):
        self.notify('reset', {})

    def close(self):
        with self._lock:
            if self.closed:
                return
            self.closed = True
            self.generation += 1
            self._cancel_start.set()
            self.state = 'closing'
            self._show_requested = False
            self._pending.clear()
            process = self.process or self._initializing
            self.process = self._initializing = None
            if process is not None:
                self._reaped.clear()
        try:
            if process is not None:
                process.close()
        finally:
            with self._lock:
                if process is not None:
                    self._reaped.set()
                if self._starting_future is None and self._reaped.is_set():
                    self.state = 'stopped'
