"""Own the selected game, hook transport, native bridge and process lifecycle."""
from dataclasses import asdict, replace
from pathlib import Path
import json
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from core import logging as journal
from core.hook_server import HookServer
from core.locking import state_operation
from engine_adapters import detect_game, uninstall_hook, game_launch_environment, engine_adapter, HookOptions, renpy_hook_directory
from injector import resolve_game_launch, launch_game, is_game_running, renpy_semantics_current
from i18n import tr, resource_path, manager


class GameSession:
    def __init__(self, *, state, config, cache, translation, state_lock, publish,
                 details, library, playtime, reading_progress, jobs, invalidate_scope,
                 on_selected, on_exit, set_status, task_active, show_overlay, sync_overlay,
                 handle_message, prepare_translation, prepare_renpy_render=None, engines=None,
                 cancelled=None, runtime_story=None, on_game_opened=None):
        self.engines = engines
        self.detect_game = engines.detect if engines else detect_game
        self.engine_adapter = engines.adapter if engines else engine_adapter
        self.state, self.config, self.cache = state, config, cache
        self.translation, self.state_lock, self.publish = translation, state_lock, publish
        self.details, self.library, self.playtime = details, library, playtime
        self.reading_progress, self.jobs = reading_progress, jobs
        self.invalidate_scope, self.on_selected, self.on_exit = invalidate_scope, on_selected, on_exit
        self.set_status, self.task_active = set_status, task_active
        self.show_overlay, self.sync_overlay = show_overlay, sync_overlay
        self.handle_message = handle_message
        self.prepare_translation = prepare_translation
        self.on_game_opened = on_game_opened
        self.prepare_renpy_render = prepare_renpy_render
        self.runtime_story = runtime_story
        self._startup_render_file = None
        self._renpy_control = None
        self._launch_record = None
        self._records_job = None
        self.closing = False
        self._hook_start_deadline = None
        self._hook_timeout_reported = False
        self.cancelled = cancelled
        self._character_cancel = threading.Event()
        self._character_scans = {}
        self._window_pick_lock = threading.Lock()
        self._window_pick_cancel = threading.Event()
        self._session_stop = threading.Event()
        self._session_thread = threading.Thread(target=self.monitor, daemon=True, name='game-session')
        self.server = HookServer(config.get('socket_port', 19876))
        self.connect_server()

    def connect_server(self):
        self.state.server = self.server
        self.server.protocol.text_received.connect(self.translation.on_text_received)
        self.server.protocol.text_event_received.connect(self.translation.on_text_event_received)
        self.server.protocol.fast_current_received.connect(self.translation.on_fast_current_received)
        self.server.protocol.prefetch_received.connect(self.translation.on_prefetch_received)
        self.server.protocol.message_received.connect(self.receive_message)

    def receive_message(self, message):
        kind = message.get('type')
        if kind == 'bridge_error':
            self.translation.reset_hook_session_state()
            self._hook_start_deadline = None
            self._hook_timeout_reported = True
            journal.emit('game', 'hook.bridge_error', level='ERROR', engine=message.get('engine'))
            journal.emit('game', 'hook.bridge_detail', message.get('message', ''), level='DEBUG', body=True)
            self.publish('error', {'code': 'ENGINE_BRIDGE', 'message': message.get('message', '')})
        else:
            if (message.get('type')=='runtime_ready' and self._startup_render_file is not None
                    and message.get('startup_render_name')==self._startup_render_file.name):
                self.discard_startup_render()
            if kind in ('hook_ready', 'presentation_ready') and self.state.target and self.state.target.engine=='renpy':
                port = message.get('control_port')
                directory = message.get('game_dir')
                if (type(port) is int and 1 <= port <= 65535 and directory
                        and os.path.normcase(os.path.realpath(directory)) ==
                        os.path.normcase(os.path.realpath(self.state.target.content_dir))):
                    self._renpy_control = (self.state.session_id, port)
            if kind == 'hook_ready':
                new_visible_port = False
                if self.state.target and self.state.target.engine=='renpy' and message.get('graph_id'):
                    self.state.graph_id=message['graph_id']
                    scope = message.get('story_scope')
                    if scope and self.runtime_story:
                        if not self.runtime_story.active:
                            self.runtime_story.resume(self.state.target, scope)
                        new_visible_port = (self.runtime_story.active is not None
                                            and message.get('story_visible_port') != self.server.visible_port)
                self._hook_start_deadline = None
                self._hook_timeout_reported = False
            elif (kind == 'presentation_ready' and self.state.target and self.state.target.engine != 'renpy'
                  and message.get('session_id') == self.state.session_id):
                # Publish readiness with the active renderer's graph already registered.
                self.state.graph_id = message.get('graph_id', '')
            elif (kind in ('current', 'prefetch') and message.get('prefetch')
                  and message.get('session_id') == self.state.session_id):
                with self.state_lock:
                    target = self.state.target
                    if (target and target.engine == message.get('engine') and not target.capabilities.prefetch
                            and (target.engine in ('godot', 'unity_il2cpp')
                                 or self.engine_adapter(target.engine).bridge_prefetch)
                            and (not message.get('screen_text') or message.get('verified_screen_prefetch'))):
                        self.state.target = replace(target, capabilities=replace(target.capabilities, prefetch=True))
                        self.publish('game', asdict(self.state.target))
            self.handle_message(message)
            if kind == 'hook_ready' and new_visible_port:
                self.jobs.submit(self.update_story_scope)

    def start(self, *, start_bridge=True):
        if start_bridge and not self.server.start():
            raise OSError(self.server.error_string)
        self._session_thread.start()

    def restart_server(self, port):
        previous_port = self.server.port
        self.server.stop()
        self.server = HookServer(port)
        self.connect_server()
        if self.state.target and self.engine_adapter(self.state.target.engine).session_identity:
            self.server.protocol.set_expected_session(self.state.session_id)
        if not self.server.start():
            self.publish('error', {'code': 'PORT_BUSY', 'message': self.server.error_string})
        elif self.state.installed and self.server.port != previous_port:
            self.state.config_dirty = True

    def send_control(self, command, payload):
        from core.hook_transport import send_control
        if command == 'presentation' and self.state.bridge:
            try:
                self.state.bridge.presentation(payload)
                return True, None
            except Exception as error:
                return False, str(error)
        if command == 'presentation' and self.state.target and self.state.target.engine == 'flash_avm1':
            return self.server.send_session(self.state.session_id, {'command':command, **payload})
        if self.state.target and self.engine_adapter(self.state.target.engine).session_identity:
            if payload.get('session_id', self.state.session_id) != self.state.session_id:
                return False, 'The game session changed'
            payload = {**payload, 'session_id': self.state.session_id}
        if self.state.target and self.state.target.engine == 'renpy':
            endpoint = self._renpy_control
            if endpoint and endpoint[0] == self.state.session_id:
                return send_control(self.server.port,command,payload,control_port=endpoint[1])
        return send_control(self.server.port,command,payload)

    def close(self, *, preserve_hook=False):
        self.closing = True
        self._character_cancel.set()
        self._hook_start_deadline = None
        self.cancel_window_pick()
        self._session_stop.set()
        if self._session_thread.is_alive():
            self._session_thread.join(timeout=2)
        self.close_bridge()
        self.server.stop()
        self.discard_startup_render()
        if (self.state.target and self.state.installed and not preserve_hook
                and not self._native_hook_in_use(self.state.target)):
            self.engine_adapter(self.state.target.engine).uninstall(self.state.target)

    @state_operation
    @journal.operation('game', 'game.selected')
    def select_game(self, path):
        if (self.state.process and self.state.process.poll() is None) or self.state.restored_running:
            raise ValueError("Close the running game before selecting another game")
        launch = resolve_game_launch(path)
        executable = launch.executable if launch else path
        target = self.detect_game(executable)
        if not target:
            raise ValueError(str(tr("dialog.unsupported_game")))
        adapter = self.engine_adapter(target.engine)
        scan_key = (target.cache_id, self.cache.game_revision(target.cache_id)) if adapter.character_scan else None
        scan_cancel = self._character_scans.get(scan_key)
        if scan_cancel is None or scan_cancel.is_set():
            self._character_cancel.set()
            self._character_cancel = threading.Event()
        else:
            self._character_cancel = scan_cancel
        self.close_bridge()
        self._hook_start_deadline = None
        self._hook_timeout_reported = False
        self.reading_progress.invalidate()
        self.invalidate_scope()
        if self.runtime_story:
            self.runtime_story.active = None
        self.state.target, self.state.executable, self.state.launch = target, executable, launch
        self.state.session_id = uuid.uuid4().hex
        self.state.graph_id = ''
        self.server.protocol.set_expected_session(self.state.session_id if adapter.session_identity else "")
        self.translation.reset_hook_session_state()
        self.translation.reset_runtime_text()
        self.cache.set_game(executable, game_id=target.cache_id, migrate_legacy=adapter.legacy_cache,
                            game_title=target.title,game_target=asdict(target),launch_path=path,
                            preload=not (self.runtime_story and self._renpy_embedded(target)))
        # Existing installations already have work records. Import and details
        # refresh metadata; selecting one must not scan the whole library.
        if not self.details.work_for(target.cache_id):
            self.details.sync(game_ids=[target.cache_id])
        target = replace(target, title=self.cache.get_game_title(target.cache_id))
        self.state.target = target
        self.on_selected(target.cache_id)
        if self._renpy_embedded(target) and self.runtime_story is None:
            self.jobs.submit(self._warm_render_pack,target)
        self.state.installed = False
        self.translation.configure_flash_prefetch()
        if scan_key is not None:
            if scan_key not in self._character_scans or self._character_scans[scan_key].is_set():
                self._character_scans[scan_key] = self._character_cancel
                self.jobs.submit(self.scan_characters, target, self._character_cancel, scan_key)
        self.state.running = is_game_running(executable)
        self.set_status("status.game_running" if self.state.running else "status.selected_engine",
                         name=target.title,engine=target.engine_label)
        self.sync_overlay()
        self.publish("game",asdict(target))
        self.publish("games",self.cache.list_saved_games(with_targets=True))
        return asdict(target)

    def track_playtime(self):
        target = self.state.target
        if not target:
            return
        games = self.details.sync(game_ids=[target.cache_id])
        def running():
            # Detaching releases the bridge handle while the game may continue.
            current=self.state.target
            if not current or current.cache_id != target.cache_id:
                return False
            process = self.state.process
            return process.poll() is None if process else is_game_running(target.exe_path)
        self.playtime.start(target.cache_id, games[0]['game_version'] if games else '', running)

    @state_operation
    @journal.operation('game', 'game.disconnected')
    def disconnect_game(self, *, keep_selected=False):
        self.cancel_window_pick()
        self._character_cancel.set()
        self.discard_startup_render()
        # Keeping the selection also keeps monitoring the still-running game.
        # The tracker resolves its process again after the bridge is released.
        if not keep_selected or not self.state.target:
            self.playtime.stop()
        if not keep_selected:
            self.cache.set_game('')
        # Finish accounting before invalidating bound data views. Restore the
        # original text while the bridge, graph and transport still authorize
        # the presentation acknowledgement.
        self.invalidate_scope()
        # File hooks can keep sending packets until the game itself exits.
        self.server.protocol.set_expected_session(uuid.uuid4().hex)
        self.close_bridge()
        self.reading_progress.invalidate()
        if keep_selected and self.state.target:
            # Hot-attach adapters must reconnect on the next click. Startup-only
            # file hooks retain their process handle and transport identity.
            if self.engine_adapter(self.state.target.engine).attach:
                self.state.process = None
            self.state.restored_running = self.state.running and self.state.process is None
        else:
            self.state.target = self.state.executable = self.state.launch = self.state.process = None
            self.state.installed = self.state.config_dirty = False
            self.state.running = self.state.restored_running = False
            self.state.session_id = ''
        self.state.graph_id = ''
        self._hook_start_deadline = None
        self._hook_timeout_reported = False
        self.server.protocol.flash_prefetch_provider = None
        self.translation.text_generation += 1
        self.translation.reset_hook_session_state()
        self.translation.reset_runtime_text()
        self.sync_overlay()
        self.set_status('status.game_detached' if keep_selected else 'main.ready')
        self.publish('game', asdict(self.state.target) if self.state.target else None)
        self.publish('game_status', {'running': self.state.running})

    def scan_characters(self, target, cancel=None, key=None):
        from renpylens_sdk.contracts import call_cancelled, CancellationSignal, ServiceError
        cancel = cancel or self._character_cancel
        signal = CancellationSignal(self.cancelled, cancel)
        token = call_cancelled.set(signal)
        try:
            if signal.is_set() or not self.config.get('auto_collect_names', True):
                return
            revision = self.cache.game_revision(target.cache_id)
            profiles = self.engine_adapter(target.engine).character_scan(target)
            if not profiles:
                return
            with self.state_lock:
                if self.closing or signal.is_set() or not self.config.get('auto_collect_names', True):
                    return
            self.cache.import_character_profiles(target.cache_id, profiles, revision)
            if not self.closing and not signal.is_set():
                if target.cache_id == self.cache.game_id:
                    self.translation.interface_names_changed(target.cache_id)
                else:
                    self.publish("characters", {"game_id":target.cache_id})
        except ServiceError as error:
            if error.code != 'CANCELLED': raise
        finally:
            call_cancelled.reset(token)
            if key is not None:
                with self.state_lock:
                    if self._character_scans.get(key) is cancel: self._character_scans.pop(key)

    def _native_hook_in_use(self, target):
        if os.name != 'nt':
            return False
        from guest_plugins import DIRECTORY, OWNER
        from renpylens_sdk.guest_files import guest_io_path
        directory = renpy_hook_directory(target) if target.engine == 'renpy' else target.content_dir
        index_path = Path(guest_io_path(directory)) / DIRECTORY / 'index.json'
        if not index_path.is_file():
            return False
        index = json.loads(index_path.read_text(encoding='utf-8'))
        if index.get('owner') != OWNER or not index.get('owned_files'):
            return False
        active = self.state.target
        process = self.state.process if active and active.cache_id == target.cache_id else None
        return bool((process and process.poll() is None) or self.is_running(target.exe_path))

    def check_uninstall_target(self, target):
        if self._native_hook_in_use(target):
            raise ValueError(tr('dialog.hook_uninstall_running', name=target.title))

    def uninstall_target(self, target):
        self.check_uninstall_target(target)
        return self.engine_adapter(target.engine).uninstall(target)

    @staticmethod
    def is_running(executable):
        return is_game_running(executable)

    @journal.operation('game', 'hook.installed')
    def install_bridge(self):
        target = self.state.target
        if not target:
            raise ValueError("Select a game first")
        ok, message = self.engine_adapter(target.engine).install(target, self.hook_options())
        if not ok:
            raise RuntimeError(message)
        self.state.installed = True
        self.state.config_dirty = False
        return {"message":message}

    def hook_options(self):
        return HookOptions(str(resource_path('assets', '_translator_hook.rpy')),
            str(resource_path('assets', 'RenpyLensBridge.js')), self.server.port, self.state.session_id,
            self.config.get('prefetch_count', 10))

    def pick_window(self):
        from window_picker import pick_window_process
        if not self._window_pick_lock.acquire(blocking=False):
            raise ValueError(str(tr('main.select_game_window_pending')))
        try:
            self._window_pick_cancel.clear()
            return {'pid': pick_window_process(self._window_pick_cancel)}
        finally:
            self._window_pick_lock.release()

    def cancel_window_pick(self):
        self._window_pick_cancel.set()

    @state_operation
    def attach_process(self, pid):
        from core.game_connection import game_target_for_process
        from process_runtime import process_ancestry
        target = game_target_for_process(pid)
        if not self.state.target or os.path.normcase(target.exe_path) != os.path.normcase(self.state.executable):
            self.select_game(target.exe_path)
        elif self.state.process and self.state.process.poll() is None:
            current_pid = self.state.process.pid
            if current_pid not in process_ancestry(pid) and pid not in process_ancestry(current_pid):
                raise ValueError(str(tr('dialog.game_connection_active')))
        self.prepare_translation()
        result = self.attach_running(pid=pid)
        self.state.running = True
        self.publish('game_status', {'running': True})
        return result

    @state_operation
    def start_game(self):
        if not self.state.target:
            raise ValueError("Select a game first")
        self.prepare_translation()
        if ((self.state.process and self.state.process.poll() is None)
                or is_game_running(self.state.executable)):
            self.state.running = True
            self.publish("game_status", {"running":True})
            return self.attach_running()
        return self.launch_selected()

    @journal.operation('game', 'game.attached')
    def attach_running(self, *, pid=None):
        adapter = self.engine_adapter(self.state.target.engine)
        self.server.protocol.set_expected_session(self.state.session_id if adapter.session_identity else '')
        self.translation.configure_flash_prefetch()
        pending = self.state.process and self.state.process.poll() is None
        attached = False
        if adapter.attach_requires_restart:
            if not (self.state.bridge and self.state.bridge.connected):
                raise ValueError(str(tr("dialog.rgss3_restart_required")))
        elif adapter.bridge_factory:
            self.start_bridge(attach=True, **({'pid': pid} if pid is not None else {}))
        elif adapter.attach and (pid is not None or not (self.translation.hook_session_ready or
                (adapter.pending_launch_is_attached and pending)) or
                (not adapter.pending_launch_is_attached and self.state.config_dirty)):
            if adapter.install_before_attach and (not self.state.installed or self.state.config_dirty):
                self.install_bridge()
            self.translation.reset_hook_session_state()
            self.state.process = adapter.attach(self.state.target, self.hook_options(), pid)
            attached = True
        elif not (self.translation.hook_session_ready or pending):
            raise ValueError(str(tr("dialog.hook_restart_required", engine=self.state.target.engine_label)))
        if self.state.process is None:
            self.state.restored_running = True
        self.track_playtime()
        if self.state.target.engine in {'flash_avm1', 'godot'}:
            # File hooks keep their socket while detached. Re-handshake and
            # capture the actual paused page without depending on presentation
            # availability (which was invalidated on disconnect).
            self.send_control('presentation', dict(action='snapshot',
                session_id=self.state.session_id, request_id=uuid.uuid4().hex))
        if adapter.reading_snapshot and not attached:
            self.translation.send_hook_control_command('reading_snapshot', {})
        if not self.translation.hook_runtime_ready:
            self.set_status("status.waiting_dialogue")
        if not os.environ.get("WAYLAND_DISPLAY"):
            self.show_overlay()
        if self.on_game_opened:
            self.on_game_opened()
        return {"running":True}

    @journal.operation('game', 'game.started')
    def launch_selected(self):
        target = self.state.target
        adapter = self.engine_adapter(target.engine)
        self.server.protocol.set_expected_session(self.state.session_id if adapter.session_identity else '')
        if (not self.state.installed or self.state.config_dirty
                or (target.engine == 'renpy' and not renpy_semantics_current(
                    self.hook_options().renpy_source, renpy_hook_directory(target)))):
            self.install_bridge()
        spec = self.state.launch
        if self.engine_adapter(self.state.target.engine).bridge_factory:
            self.start_bridge()
        else:
            if self.engine_adapter(self.state.target.engine).hook_startup_timeout:
                self.translation.reset_hook_session_state()
            environment=adapter.launch_environment(self.state.target)
            environment=self.startup_render_environment(environment)
            self.state.process = launch_game(self.state.executable,arguments=spec.arguments if spec else (),
                working_directory=spec.working_directory if spec else None,environment=environment)
            if self.state.process is None:self.discard_startup_render()
        timeout = self.engine_adapter(self.state.target.engine).hook_startup_timeout
        self._hook_timeout_reported = False
        self._hook_start_deadline = time.monotonic() + timeout if timeout and not self.translation.hook_session_ready else None
        deferred_records = (self._renpy_embedded(self.state.target) or
                            self.runtime_story is not None and self.runtime_story.active is not None)
        if deferred_records:
            self._launch_record = (self.state.session_id,self.state.target.cache_id)
        else:
            self.library.record_launch(self.state.target.cache_id)
            self.track_playtime()
        self.state.running = True
        if deferred_records:
            self._schedule_records()
        self.set_status("status.waiting_dialogue")
        if not os.environ.get("WAYLAND_DISPLAY"):
            self.show_overlay()
        self.publish("game_status", {"running":True})
        self.publish("games",self.cache.list_saved_games(with_targets=True))
        if self.state.process is not None and self.on_game_opened:
            self.on_game_opened()
        return {"running":True}

    def _renpy_embedded(self,target):
        return (target and target.engine=='renpy' and self.prepare_renpy_render is not None
                and self.config.get('translation_presentation_modes',{}).get(target.cache_id)=='embedded')

    def _warm_render_pack(self,target):
        from renpylens_semantics.renpy_adapter import graph_id_for
        try:
            if self.state.target == target and not self.closing:
                self.prepare_renpy_render(graph_id_for(target.content_dir))
        except Exception as error:
            journal.exception('translation','presentation.pack_warm_failed',error)

    def startup_render_environment(self, environment):
        target=self.state.target
        self.discard_startup_render()
        if (target and target.engine=='renpy' and self.runtime_story is not None
                and self.runtime_story.supported(target) and self.runtime_story.authorize()):
            descriptor = self.runtime_story.launch(target, self.config)
            self.runtime_story.refresh_names(descriptor['scope'], self.config, self.cache.characters)
            descriptor['visible_port'] = self.server.visible_port
            return {**(os.environ if environment is None else environment),
                    'RENPYLENS_STORY_RUNTIME':json.dumps(descriptor, ensure_ascii=True),
                    'RENPYLENS_LIVE_PAGE_PROTOCOL':'2', 'RENPYLENS_VISIBLE_PAGE_REVISION':'1'}
        if not self._renpy_embedded(target):
            return environment
        from renpylens_semantics.renpy_adapter import graph_id_for
        started=time.perf_counter()
        try:
            snapshot=self.prepare_renpy_render(graph_id_for(target.content_dir))
            if not snapshot:return environment
            if snapshot['game_id']!=target.cache_id or snapshot['target_lang']!=self.config['target_lang']:
                return environment
            encoded=json.dumps(snapshot,ensure_ascii=True,separators=(',',':')).encode('ascii')
            with tempfile.NamedTemporaryFile(prefix='renpylens-render-',suffix='.json',delete=False) as stream:
                self._startup_render_file=Path(stream.name)
                stream.write(encoded)
            journal.emit('translation','presentation.startup_staged',unit_count=len(snapshot['units']),
                         duration_ms=round((time.perf_counter()-started)*1000))
            return {**(os.environ if environment is None else environment),
                    'RENPYLENS_STARTUP_RENDER':str(self._startup_render_file),
                    'RENPYLENS_LIVE_PAGE_PROTOCOL':'2', 'RENPYLENS_VISIBLE_PAGE_REVISION':'1'}
        except Exception as error:
            self.discard_startup_render()
            journal.exception('translation','presentation.startup_failed',error)
            return environment

    def update_story_scope(self):
        if (self.runtime_story is not None and self.runtime_story.active and self._renpy_control
                and self.state.target and self.runtime_story.active[0] == self.state.target.cache_id):
            descriptor = self.runtime_story.bootstrap(self.config)
            self.runtime_story.refresh_names(descriptor['scope'], self.config, self.cache.characters)
            self.send_control('story_scope', dict(descriptor, visible_port=self.server.visible_port,
                              session_id=self.translation.hook_control_session))

    def discard_startup_render(self):
        if self._startup_render_file is None:return
        try:self._startup_render_file.unlink(missing_ok=True)
        except OSError:return
        self._startup_render_file=None

    def start_bridge(self, *, attach=False, pid=None):
        if self.state.bridge and self.state.bridge.connected:
            return
        self.close_bridge()
        if not self.state.installed or self.state.config_dirty:
            self.install_bridge()
        self.translation.reset_hook_session_state()
        def receive(packet):
            with self.state_lock:
                if self.closing or self.state.bridge is not bridge:
                    return
                if packet["type"] == "bridge_error":
                    self.translation.reset_hook_session_state()
                    journal.emit("game", "hook.bridge_error", level="ERROR", engine=self.state.target.engine)
                    journal.emit("game", "hook.bridge_detail", packet["message"], level="DEBUG", body=True)
                    self.publish("error", {"code":"ENGINE_BRIDGE", "message":packet["message"]})
                else:
                    self.server.protocol.receive_packet(json.dumps(packet,ensure_ascii=False).encode("utf-8"),
                                                        native_bridge=True)
        bridge = self.engine_adapter(self.state.target.engine).bridge_factory(
            self.state.target, self.state.session_id, receive, self.config.get('prefetch_count', 10))
        self.state.bridge = bridge
        spec = self.state.launch
        try:
            bridge.start(self.state.executable, arguments=spec.arguments if spec else "",
                         working_directory=spec.working_directory if spec else None, attach=attach,
                         **({'pid': pid} if pid is not None else {}))
        except Exception:
            self.close_bridge()
            self.state.installed = False
            raise
        self.state.process = bridge

    def close_bridge(self):
        bridge, self.state.bridge = self.state.bridge, None
        if bridge:
            if self.state.process is bridge:
                self.state.process = None
                self.state.restored_running = self.state.running
            bridge.close()

    def monitor(self):
        from renpylens_sdk.contracts import ServiceError
        try:
            self._monitor()
        except ServiceError as error:
            if not (self.cancelled and self.cancelled.is_set() and error.code in ('PLUGIN_STOPPED','CANCELLED','SERVICE_UNAVAILABLE')):
                raise

    def _monitor(self):
        while not self._session_stop.wait(.5):
            if self.closing:
                return
            with self.state_lock:
                if self._renpy_embedded(self.state.target):
                    self._schedule_records()
                else:
                    self.playtime.tick()
                    self.reading_progress.flush()
                self.check_hook_timeout()
                process = self.state.process
                game_exe = self.state.executable
                if process is None and not (self.state.restored_running or self.state.running):
                    continue
                exit_code = process.poll() if process is not None else None
                if process is not None and exit_code is None:
                    continue
                if process is None and is_game_running(game_exe):
                    continue
                self.state.restored_running = False
                self.close_bridge()
                self.state.process = None
                self.state.running = False
                self.discard_startup_render()
                self._hook_start_deadline = None
                self.translation.reset_hook_session_state()
                self.on_exit()
                self.set_status("status.game_exited_bulk" if self.task_active() else "status.game_exited")
                self.publish("game_status", {"running":False})
                journal.emit("game", "game.exited", game_id=self.cache.game_id, exit_code=exit_code)

    def _schedule_records(self):
        if self.closing or (self._records_job and not self._records_job.done()):
            return
        self._records_job=self.jobs.submit(self._write_session_records)

    def _write_session_records(self):
        launch=self._launch_record
        try:
            if launch and launch[0]==self.state.session_id:
                self.library.record_launch(launch[1])
                if self.state.running and self._launch_record==launch:
                    self.track_playtime()
                if self._launch_record==launch:
                    self._launch_record=None
            self.playtime.tick()
            self.reading_progress.flush()
        except sqlite3.OperationalError as error:
            if 'locked' not in str(error).lower() and 'busy' not in str(error).lower():
                journal.exception('game','game.session_records_failed',error)
        except Exception as error:
            if not self.closing:
                journal.exception('game','game.session_records_failed',error)

    def check_hook_timeout(self):
        with self.state_lock:
            if self._hook_start_deadline is None:
                # A desktop handoff can restore a still-pending launch.
                if (not self._hook_timeout_reported and self.state.restored_running and self.state.installed and self.state.target
                        and not self.translation.hook_session_ready):
                    timeout = self.engine_adapter(self.state.target.engine).hook_startup_timeout
                    if timeout:
                        self._hook_start_deadline = time.monotonic() + timeout
                return
            if self.translation.hook_session_ready or not self.state.running:
                self._hook_start_deadline = None
            elif time.monotonic() >= self._hook_start_deadline:
                self._hook_start_deadline = None
                self._hook_timeout_reported = True
                self.publish('error', {'code': 'ENGINE_BRIDGE_TIMEOUT', 'message': str(tr(
                    'dialog.hook_startup_timeout', engine=self.state.target.engine_label))})
                journal.emit('game', 'hook.startup_timeout', level='ERROR', engine=self.state.target.engine)

    @state_operation
    @journal.operation('game', 'hook.uninstalled')
    def uninstall_bridge(self):
        if not self.state.target:
            raise ValueError("Select a game first")
        self.check_uninstall_target(self.state.target)
        self.close_bridge()
        self._hook_start_deadline = None
        ok, message = self.engine_adapter(self.state.target.engine).uninstall(self.state.target)
        if not ok:
            raise RuntimeError(message)
        self.state.installed = False
        self.translation.reset_hook_session_state()
        return {"message":message}
