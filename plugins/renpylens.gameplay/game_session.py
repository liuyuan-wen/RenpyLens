"""Own the selected game, hook transport, native bridge and process lifecycle."""
from dataclasses import asdict, replace
from functools import wraps
from contextvars import ContextVar
from pathlib import Path
import json
import os
import sqlite3
import hashlib
import re
import psutil
import tempfile
import threading
import time
import uuid
from core import logging as journal
from renpylens_sdk.contracts import ServiceError, CancellationSignal, call_cancelled
from core.hook_server import HookServer
from core.locking import state_operation
from engine_adapters import detect_game, uninstall_hook_result, game_launch_environment, engine_adapter, HookOptions, renpy_hook_directory
from injector import HookRemovalResult, resolve_game_launch, launch_game, is_game_running, renpy_semantics_current
from i18n import tr, resource_path, manager


_STARTUP_WORKSET_BYTES = 64 * 1024


def _encode_startup_render(snapshot):
    def encode(value):
        return json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode('ascii')

    full = encode(snapshot)
    if len(full) <= _STARTUP_WORKSET_BYTES:
        return full
    # Keep the complete object readable by installed older Hooks. A current
    # Hook can consume this first line and request the rest through cache_sync.
    workset = {key: snapshot[key] for key in ('pack_version', 'game_id', 'target_lang',
        'graph_id', 'text_format', 'font_generation', 'layout_policy', 'source_fonts', 'fonts', 'labels')
        if key in snapshot}
    header = b'{"_startup_workset":' + encode(workset)[:-1] + b',"units":['
    remaining = _STARTUP_WORKSET_BYTES - len(header) - len(b']},\n')
    interface_roles = ('ui', 'shared_ui', 'numeric_ui')
    # Any cached control may be the title's first Text, including a custom
    # copyright or mod button after the standard labels. The byte/row budget
    # limits speculative story rows; it must not truncate the UI mirror.
    units = [encode(row) for row in snapshot['units'] if row['role'] in interface_roles]
    remaining -= sum(len(row)+1 for row in units)
    for row in snapshot['units']:
        if row['role'] in interface_roles or len(units)>=96:
            continue
        data=encode(row)
        if len(data)+1<=remaining:
            units.append(data)
            remaining-=len(data)+1
    return header + b','.join(units) + b']},\n' + full[1:]


def session_command(method):
    """Serialize user commands while leaving hook receipts free to commit state."""
    @wraps(method)
    def run(self, *args, **kwargs):
        with self._commands:
            return method(self, *args, **kwargs)
    return run


# Thread/task local admission plus a durable witness for callbacks on worker threads.
_bridge_permission = ContextVar('game_bridge_permission', default=True)
_control_admission = ContextVar('game_control_admission', default=None)


def check_control_admission():
    check = _control_admission.get()
    if check is not None:
        check()


def bridge_operation(method):
    @wraps(method)
    def run(self, *args, allow_bridge_install=True, **kwargs):
        allowed = allow_bridge_install and _bridge_permission.get()
        # Some internal isolated callers construct a session before __init__.
        with self.__dict__.setdefault('_commands', threading.RLock()):
            check_control_admission()
            token = _bridge_permission.set(allowed)
            try:
                return method(self, *args, allow_bridge_install=allowed, **kwargs)
            finally:
                _bridge_permission.reset(token)
    return run


def _collect_startup_snapshots():
    # Only this format carries ownership, producer identity and a payload digest.
    from renpylens_sdk.native_guests import _retry_cache_cleanup
    try:
        _retry_cache_cleanup()
    except (ValueError, OSError, sqlite3.Error) as error:
        journal.exception('game', 'hook.cache_cleanup_deferred', error)
    root = Path(tempfile.gettempdir())
    for path in root.glob('renpylens-render-v1-*.json'):
        match = re.fullmatch(r'renpylens-render-v1-(\d+)-([0-9a-f]{64})-([0-9a-f]{32})\.json', path.name)
        if not match or path.is_symlink() or not path.is_file():
            continue
        try:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != match[2]:
                continue
            owner = json.loads(data).get('_snapshot_owner', {})
            if owner.get('id') != match[3]:
                continue
            try:
                if psutil.Process(int(match[1])).create_time() == owner['producer_started']:
                    continue
            except psutil.NoSuchProcess:
                pass
            if not is_game_running(owner['executable']):
                path.unlink()
        except (ValueError, OSError, KeyError, AttributeError, psutil.AccessDenied):
            continue


class GameSession:
    def __init__(self, *, state, config, cache, translation, state_lock, publish,
                 details, library, playtime, reading_progress, jobs, invalidate_scope,
                 on_selected, on_exit, set_status, task_active, show_overlay, sync_overlay,
                 handle_message, prepare_translation, prepare_renpy_render=None, prepare_renpy_launch=None,
                 prepare_content_graph=None, prepare_rpgmaker_render=None, engines=None,
                 cancelled=None, runtime_story=None, on_game_opened=None):
        self.engines = engines
        self.detect_game = engines.detect if engines else detect_game
        self.engine_adapter = engines.adapter if engines else engine_adapter
        self.state, self.config, self.cache = state, config, cache
        self.translation, self.state_lock, self.publish = translation, state_lock, publish
        self._commands = threading.RLock()
        self.details, self.library, self.playtime = details, library, playtime
        self.reading_progress, self.jobs = reading_progress, jobs
        self.invalidate_scope, self.on_selected, self.on_exit = invalidate_scope, on_selected, on_exit
        self.set_status, self.task_active = set_status, task_active
        self.show_overlay, self.sync_overlay = show_overlay, sync_overlay
        self.handle_message = handle_message
        self.prepare_translation = prepare_translation
        self.on_game_opened = on_game_opened
        self.prepare_renpy_render = prepare_renpy_render
        self.prepare_renpy_launch = prepare_renpy_launch
        self.prepare_content_graph = prepare_content_graph
        self.prepare_rpgmaker_render = prepare_rpgmaker_render
        self.runtime_story = runtime_story
        self.on_story_verified = None
        self._startup_render_file = None
        self._startup_story = None
        self._warm_graph = None
        self._warm_job = None
        self._story_session = None
        self._expected_story_version = None
        self._renpy_control = None
        self._rpgmaker_control = None
        self._rpgmaker_hook_ready = False
        self.rpgmaker_render_scope = None
        self._renpy_attach_generation = None
        self.connection_epoch = 0
        self._ready_seq = -1
        self._revisioned_ready = False
        self._renderer_ready = None
        self._requested_story = self._applied_story = None
        self._story_guest = self._story_baseline = self._retired_story = None
        self._renpy_presentation_ready = False
        self._story_preparing = self._story_sending = None
        self._early_story_ready = {}
        self._story_sent = False
        self._scope_retry_at = None
        self._scope_attempts = 0
        self._launch_record = None
        self._records_job = None
        self.closing = False
        self._hook_start_deadline = None
        self._hook_timeout_reported = False
        self.cancelled = cancelled
        self._character_cancel = threading.Event()
        self._character_scan_key = None
        self._character_scans = {}
        self._window_pick_lock = threading.Lock()
        self._window_pick_cancel = threading.Event()
        self._session_stop = threading.Event()
        self._session_thread = threading.Thread(target=self.monitor, daemon=True, name='game-session')
        self.server = HookServer(config.get('socket_port', 19876))
        self.connect_server()

    def connect_server(self):
        self.state.server = self.server
        protocol = self.server.protocol
        protocol.text_received.connect(self.translation.on_text_received)
        protocol.text_event_received.connect(self.translation.on_text_event_received)
        protocol.fast_current_received.connect(self.translation.on_fast_current_received)
        protocol.prefetch_received.connect(self.translation.on_prefetch_received)
        protocol.message_received.connect(self.receive_message)

    def _accept_renpy_ready(self, message):
        target, session = self.state.target, self.state.session_id
        directory, runtime = message.get('game_dir'), message.get('session_id')
        endpoint = self._renpy_control
        if (not runtime or self.closing or self.server.protocol.expected_session not in ('', runtime)
                or endpoint and (endpoint[0], endpoint[2]) != (session, runtime)):
            return False
        if directory:
            if os.path.normcase(os.path.realpath(directory)) != os.path.normcase(os.path.realpath(target.content_dir)):
                return False
        elif message['type'] == 'presentation_ready' or runtime != session:
            return False
        pid = message.get('runtime_pid')
        managed = getattr(getattr(self.state, 'process', None), 'pid', None)
        if pid is not None and (type(pid) is not int or pid <= 0):
            return False
        if pid and managed and pid != managed:
            from process_runtime import process_ancestry
            if managed not in process_ancestry(pid):
                return False
        port = message.get('control_port')
        seq = message.get('event_seq', -1)
        if port is not None and (type(port) is not int or not 1 <= port <= 65535):
            return False
        if not endpoint and not (directory and port) and runtime != session:
            return False
        if not endpoint and port and type(managed) is int and pid is None:
            # A legacy hook has no PID field. Verify its listener once before
            # accepting its runtime for a managed launch or explicit attach.
            try:
                process = psutil.Process(managed)
                if not any(conn.status == psutil.CONN_LISTEN and conn.laddr.port == port
                           for owner in [process, *process.children(recursive=True)]
                           for conn in owner.net_connections(kind='tcp')):
                    return False
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                return False
        changed_port = endpoint and port and port != endpoint[1]
        if changed_port and (not pid or type(seq) is not int or seq <= self._ready_seq):
            return False
        generation = message.get('game_extensions_session')
        if (endpoint and generation and self._renpy_attach_generation
                and generation != self._renpy_attach_generation and seq <= self._ready_seq):
            return False
        graph = message.get('graph_id', '')
        revision = message.get('scope_revision')
        request = self._requested_story
        if (endpoint and graph != self.state.graph_id and type(seq) is int
                and 0 <= seq < self._ready_seq and not request):
            return False
        retired = self._retired_story
        if (not request and not changed_port and retired
                and (graph, revision) == (retired['scope'][2], retired['scope_revision'])):
            self._applied_story, self._retired_story = retired, None
        elif request and not changed_port:
            matches = graph == request['scope'][2] and revision == request['scope_revision']
            # Older hooks only witness the complete applied scope on hook_ready.
            if not self._revisioned_ready and 'scope_revision' not in message and message.get('story_scope'):
                matches = graph == request['scope'][2] and tuple(message['story_scope']) == tuple(request['scope'])
            if not matches:
                # A refresh in flight must not suppress renderer readiness for
                # the already confirmed scope. Unrelated witnesses stay fenced.
                if (graph, revision) != self._story_baseline:
                    return False
            elif not self._story_sent:
                # The Guest can acknowledge while sendall is returning. Only a
                # successful delivery may make this witness authoritative.
                if self._story_sending is request:
                    self._early_story_ready[message['type']] = message
                return False
            else:
                self._applied_story, self._requested_story = request, None
                self._retired_story = self._scope_retry_at = None
        elif not request and self._applied_story and (graph != self._applied_story['scope'][2] or
                (self._revisioned_ready and revision != self._applied_story['scope_revision'])):
            return False
        if directory and port:
            if not endpoint or changed_port:
                # Reattaching can reuse a selection after disconnect or cleanup.
                self._character_scan_key = target.cache_id, self.cache.game_revision(target.cache_id)
                if self._character_cancel.is_set():
                    self._character_cancel = threading.Event()
            if changed_port:
                self.connection_epoch += 1
                self._story_session = None
                self._story_guest = self._retired_story = None
                self._renpy_presentation_ready = False
            self._renpy_control = session, port, runtime
            if message.get('game_extensions_session') and message['type'] == 'hook_ready':
                self._renpy_attach_generation = message['game_extensions_session']
            if self.server.protocol.expected_session != runtime:
                self.server.protocol.set_expected_session(runtime)
        if type(seq) is int:
            self._ready_seq = max(seq, self._ready_seq)
        self._revisioned_ready |= 'scope_revision' in message
        if changed_port and request:
            self._requested_story = None
            self._story_sending = None
            self._early_story_ready.clear()
            self._story_sent = False
            self._scope_attempts = 0
            self._scope_retry_at = None
        self._story_baseline = (graph, revision)
        if graph:
            self.state.graph_id = graph
        return True

    def receive_message(self, message):
        names = None
        target = self.state.target
        if 'character_profiles' in message:
            message = message.copy()
            profiles = message.pop('character_profiles')
            if (message.get('type') == 'runtime_ready' and target and target.engine == 'renpy'
                    and isinstance(profiles, list) and profiles):
                self._import_store_profiles(target, message, profiles)
        if str(message.get('type') or '').startswith('reading_') and target and target.engine == 'renpy':
            generation = self._renpy_attach_generation
            if generation and message.get('game_extensions_session') != generation:
                return
        if message.get('type') == 'story_scope_result':
            with self.state_lock:
                request = self._requested_story
                if (request and message.get('session_id') == request['session_id']
                        and message.get('scope_revision') == request['scope_revision']
                        and message.get('connection_generation') == request['connection_generation']):
                    self._requested_story = self._scope_retry_at = self._story_sending = None
                    self._early_story_ready.clear()
            return
        if (message.get('type') in ('hook_ready', 'presentation_ready', 'presentation_status')
                and target and target.engine in ('rpgmaker_mv', 'rpgmaker_mz')):
            with self.state_lock:
                if (self.closing or self.state.target is not target
                        or message.get('session_id') != self.state.session_id
                        or message.get('engine', target.engine) != target.engine):
                    return
                port = message.get('control_port')
                if port is not None:
                    if type(port) is not int or not 1 <= port <= 65535:
                        return
                    graph = message.get('graph_id', '')
                    endpoint = (self.state.session_id, port, graph)
                    if self._rpgmaker_control and self._rpgmaker_control != endpoint:
                        return
                    self._rpgmaker_control = endpoint
                if message['type'] == 'hook_ready':
                    if getattr(self, '_rpgmaker_hook_ready', False):
                        return
                    self._rpgmaker_hook_ready = True
        if (message.get('type') in ('hook_ready', 'presentation_ready')
                and target and target.engine == 'renpy'):
            with self.state_lock:
                previous = self._applied_story
                if self.state.target is not target or not self._accept_renpy_ready(message):
                    return
                applied = self._applied_story
                if applied is not previous and (not previous or previous['scope'] != applied['scope']):
                    names = applied, self.connection_epoch
                session, epoch = self.state.session_id, self.connection_epoch
            if (self.state.session_id, self.connection_epoch) != (session, epoch):
                return
        self._receive_message(message)
        if names:
            self.jobs.submit(self._prepare_story_names, *names)

    def _receive_message(self, message):
        kind = message.get('type')
        target = self.state.target
        if kind == 'bridge_error':
            expected = self.state.session_id
            if self.state.target and self.state.target.engine == 'renpy':
                expected = self.server.protocol.expected_session
            if message.get('session_id') and expected and message['session_id'] != expected:
                return
            self.translation.reset_hook_session_state()
            self._hook_start_deadline = None
            self._hook_timeout_reported = True
            journal.emit('game', 'hook.bridge_error', level='ERROR', engine=message.get('engine'))
            journal.emit('game', 'hook.bridge_detail', message.get('message', ''), level='DEBUG', body=True)
            self.publish('error', {'code': 'ENGINE_BRIDGE', 'message': message.get('message', '')})
            self._renderer_ready = None
            self.handle_message(message)
        else:
            if (message.get('type')=='runtime_ready' and self._startup_render_file is not None
                    and message.get('startup_render_name')==self._startup_render_file.name):
                self.discard_startup_render()
            if kind == 'hook_ready':
                needs_story_update = False
                if (target and target.engine in ('rpgmaker_mv','rpgmaker_mz','yofu')
                        and message.get('session_id') == self.state.session_id):
                    self.state.graph_id = message.get('graph_id','')
                if target and target.engine=='renpy':
                    scope = message.get('story_scope') or ()
                    pending = message.get('pending_story_game')
                    endpoint = self._renpy_control
                    declared = (len(scope) == 4 and scope[0] == target.cache_id
                                or pending == target.cache_id)
                    if (declared and self.runtime_story and endpoint and self.runtime_story.supported(target)
                            and self.runtime_story.authorize()):
                        with self.state_lock:
                            if (self.closing or self.state.target is not target or self._renpy_control != endpoint
                                    or endpoint[2] != message['session_id']):
                                return
                            first_declaration = self._story_guest != endpoint
                            self._story_guest = endpoint
                            previous_expected = self._expected_story_version
                            if len(scope) == 4 and scope[0] == target.cache_id:
                                self._expected_story_version = scope[2]
                            active = self.runtime_story.active
                            already_active = (
                                self._story_session == self.state.session_id
                                and (previous_expected == self._expected_story_version or self._applied_story)
                                and len(scope) == 4 and active and active[:2] == (scope[0], scope[2])
                                and message.get('story_visible_port') == self.server.visible_port
                            )
                            if (self._expected_story_version or pending == target.cache_id) and not already_active:
                                self._prepare_story()
                            needs_story_update = (first_declaration or not scope
                                                  or message.get('story_visible_port') != self.server.visible_port)
                            epoch = self.connection_epoch
                self._hook_start_deadline = None
                self._hook_timeout_reported = False
            elif (kind == 'presentation_ready' and self.state.target and self.state.target.engine != 'renpy'
                  and message.get('session_id') == self.state.session_id):
                # Publish readiness with the active renderer's graph already registered.
                graph = message.get('graph_id', '')
                if self.state.target.engine in ('rpgmaker_mv','rpgmaker_mz','yofu') and self.state.graph_id and self.state.graph_id != graph:
                    self._renderer_ready = message
                    return
                self.state.graph_id = graph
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
            if kind in ('hook_ready', 'presentation_ready'):
                # Connection witnesses belong to this host, not session.message subscribers.
                message = {key:value for key,value in message.items() if key not in ('runtime_pid', 'scope_revision')}
            self.handle_message(message)
            if (kind == 'hook_ready' and self.state.target
                    and self.state.target.engine in ('rpgmaker_mv','rpgmaker_mz','yofu')):
                early, self._renderer_ready = self._renderer_ready, None
                if (early and early.get('session_id') == self.state.session_id
                        and early.get('graph_id','') == self.state.graph_id):
                    self._receive_message(early)
            if (kind == 'presentation_ready' and target and target.engine == 'renpy'
                    and message.get('can_write', True)):
                with self.state_lock:
                    if self.state.target is not target or not self._renpy_control or (
                            self._renpy_control[2] != message['session_id']):
                        return
                    first = not self._renpy_presentation_ready
                    self._renpy_presentation_ready = True
                    epoch = self.connection_epoch
                if first:
                    self.jobs.submit(self.update_story_scope, connection_epoch=epoch)
            elif (kind == 'hook_ready' and needs_story_update and self._renpy_presentation_ready
                  and self.runtime_story.active):
                self.jobs.submit(self.update_story_scope, connection_epoch=epoch)

    def start(self, *, start_bridge=True):
        if start_bridge and not self.server.start():
            raise OSError(self.server.error_string)
        self._session_thread.start()

    def restart_server(self, port):
        previous = self.server
        if port == getattr(previous, 'requested_port', previous.port):
            return True
        if (self.state.running or self.state.restored_running or
                self.state.process is not None and self.state.process.poll() is None):
            return False
        replacement = HookServer(port)
        if not replacement.start():
            self.publish('error', {'code': 'PORT_BUSY', 'message': replacement.error_string})
            return False
        with self.state_lock:
            process = self.state.process
            keep = (self.server is not previous or self.state.running or self.state.restored_running
                    or process is not None and process.poll() is None)
            if not keep:
                if self.state.target and self.engine_adapter(self.state.target.engine).session_identity:
                    replacement.protocol.set_expected_session(self.state.session_id)
                self.server = replacement
                self.connect_server()
                if self.state.installed:
                    self.state.config_dirty = True
        if keep:
            replacement.stop()
            return False
        previous.stop()
        return True

    def send_control(self, command, payload, *, connection=None):
        from core.hook_transport import send_control
        with self.state_lock:
            target, session = self.state.target, self.state.session_id
            server = self.server
            endpoint = self._renpy_control if target and target.engine == 'renpy' else None
            attach_generation = self._renpy_attach_generation if endpoint else None
            rpgmaker = (getattr(self, '_rpgmaker_control', None) if target
                        and target.engine in ('rpgmaker_mv', 'rpgmaker_mz') else None)
            if rpgmaker and (rpgmaker[0], rpgmaker[2]) != (session, self.state.graph_id):
                rpgmaker = None
            render_scope = getattr(self, 'rpgmaker_render_scope', None) if rpgmaker else None
            bridge = self.state.bridge
            if connection is not None and connection != (server, endpoint, self.connection_epoch):
                return False, 'The game runtime changed'
            if (command == 'presentation' and payload.get('graph_id')
                    and payload['graph_id'] != self.state.graph_id):
                return False, 'The game graph changed'
        if command == 'presentation' and bridge:
            try:
                bridge.presentation(payload)
                return True, None
            except Exception as error:
                return False, str(error)
        if command == 'presentation' and target and target.engine == 'flash_avm1':
            return server.send_session(session, {'command':command, **payload})
        if target and self.engine_adapter(target.engine).session_identity:
            if payload.get('session_id', session) != session:
                return False, 'The game session changed'
            payload = {**payload, 'session_id': session}
        if target and target.engine == 'renpy' and endpoint and endpoint[0] == session:
            if payload.get('session_id', endpoint[2]) != endpoint[2]:
                return False, 'The game runtime changed'
            if command in ('presentation', 'story_warm') and attach_generation:
                payload = {**payload,'connection_generation':attach_generation}
            return send_control(server.port, command, payload, control_port=endpoint[1])
        if rpgmaker:
            if command == 'presentation' and render_scope and payload.get('action') == 'mode':
                payload = {'render_scope_epoch':render_scope[0],'target_lang':render_scope[1],**payload}
            return send_control(server.port, command, payload, control_port=rpgmaker[1])
        return send_control(server.port, command, payload)

    def close(self, *, preserve_hook=False):
        with self.state_lock:
            self.closing = True
            detached = self._stop_story()
        if detached:
            self._detach_story(*detached)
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

    @session_command
    @journal.operation('game', 'game.selected')
    def select_game(self, path):
        if (self.state.process and self.state.process.poll() is None) or self.state.restored_running:
            raise ValueError("Close the running game before selecting another game")
        launch = resolve_game_launch(path)
        executable = launch.executable if launch else path
        target = self.detect_game(executable)
        if not target:
            raise ValueError(str(tr("dialog.unsupported_game")))
        self.invalidate_scope()
        adapter = self.engine_adapter(target.engine)
        scan_key = (target.cache_id, self.cache.game_revision(target.cache_id)) if adapter.character_scan else None
        session = self._begin_selection(launch, executable, target, adapter, scan_key)
        # The lifecycle command owns the destination scope while the
        # repository loads and normalizes its hot rows.
        self.cache.set_game(executable, game_id=target.cache_id, migrate_legacy=adapter.legacy_cache,
                            game_title=target.title,game_target=asdict(target),launch_path=path,
                            preload=not (self._renpy_embedded(target) and self._can_prepare_story(target)))
        if not self.details.work_for(target.cache_id):
            self.details.sync(game_ids=[target.cache_id])
        target = replace(target, title=self.cache.get_game_title(target.cache_id))
        running = is_game_running(executable)
        games = self.cache.list_saved_games(with_targets=True)
        with self.state_lock:
            if self.closing or self.state.session_id != session:
                from renpylens_sdk.contracts import ServiceError
                raise ServiceError('STALE_SCOPE', 'The selected game changed')
            self.state.target, self.state.running = target, running
        self.on_selected(target.cache_id)
        self._prepare_content_graph(target)
        self._queue_render_warmup(target, session)
        self.translation.configure_flash_prefetch()
        if scan_key is not None:
            if scan_key not in self._character_scans or self._character_scans[scan_key].is_set():
                self._character_scans[scan_key] = self._character_cancel
                self.jobs.submit(self.scan_characters, target, self._character_cancel, scan_key)
        self.set_status("status.game_running" if running else "status.selected_engine",
                         name=target.title,engine=target.engine_label)
        self.sync_overlay()
        self.publish("game",asdict(target))
        self.publish("games", games)
        return asdict(target)

    @state_operation
    def _begin_selection(self, launch, executable, target, adapter, scan_key):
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
        self._stop_story()
        self._warm_graph = None
        self.state.target, self.state.executable, self.state.launch = target, executable, launch
        self.state.session_id = uuid.uuid4().hex
        self.state.graph_id = ''
        self.state.installed = False
        self.server.protocol.set_expected_session(self.state.session_id if adapter.session_identity else "")
        self.translation.reset_hook_session_state()
        self.translation.reset_runtime_text()
        return self.state.session_id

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

    @session_command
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
            self.cache.set_game('', preload=False)
        # Finish accounting before invalidating bound data views. Restore the
        # original text while the bridge, graph and transport still authorize
        # the presentation acknowledgement.
        self.invalidate_scope()
        self._disconnect_game(keep_selected)
        # The target is now final. Update independent repository owners outside
        # the session lock before publishing the new desktop state.
        if not keep_selected:
            self.on_selected('')
        self.sync_overlay()
        self.set_status('status.game_detached' if keep_selected else 'main.ready')
        self.publish('game', asdict(self.state.target) if self.state.target else None)
        self.publish('game_status', {'running': self.state.running})

    @state_operation
    def _disconnect_game(self, keep_selected):
        self._stop_story()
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

    def _import_store_profiles(self, target, message, rows):
        """Finish before the HookServer runtime_ready barrier releases the first page."""
        from renpylens_semantics.character_scan import static_profiles
        with self.state_lock:
            endpoint = self._renpy_control
            key = self._character_scan_key
            if (self.closing or self.state.target is not target or not key or key[0] != target.cache_id
                    or not self.config.get('auto_collect_names', True)
                    or not endpoint or (endpoint[0], endpoint[2]) != (self.state.session_id, message.get('session_id'))
                    or message.get('engine', 'renpy') != 'renpy'):
                return
            cancel = self._character_cancel
        profiles = static_profiles(rows, renpy=True)
        for profile in profiles:
            profile['store_snapshot'] = True
        self.scan_characters(target, cancel, key, profiles=profiles)

    def scan_characters(self, target, cancel=None, key=None, *, profiles=None):
        from renpylens_sdk.contracts import call_cancelled, CancellationSignal, ServiceError
        cancel = cancel or self._character_cancel
        signal = CancellationSignal(self.cancelled, cancel)
        token = call_cancelled.set(signal)
        background = profiles is None
        try:
            if signal.is_set() or not self.config.get('auto_collect_names', True):
                return
            revision = key[1] if key else self.cache.game_revision(target.cache_id)
            if background:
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
            if background and key is not None:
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

    def hook_cleanup_status(self):
        target = self.state.target
        result = dict(game_id=target.cache_id if target else '', hook_state='unknown',
                      command='games.uninstall_bridge')
        if not target:
            result['hook_state'] = 'no_game'
        elif target.engine in ('renpy', 'rpgmaker_mv', 'rpgmaker_mz'):
            if target.engine == 'renpy':
                root = Path(renpy_hook_directory(target))
                entry = root / '_translator_hook.rpy'
                manifest = root / '.renpylens-hook.json'
            else:
                root = Path(target.content_dir)
                entry = root / 'js/plugins/RenpyLensBridge.js'
                manifest = root / '.renpylens/install.json'
            try:
                owned = False
                if entry.is_file():
                    if target.engine == 'renpy':
                        from injector import _is_legacy_renpylens_hook
                        owned = _is_legacy_renpylens_hook(entry.read_bytes())
                    else:
                        from engine_adapters import _is_legacy_rpgmaker_bridge
                        owned = _is_legacy_rpgmaker_bridge(entry.read_bytes())
                if owned:
                    result['hook_state'] = 'present'
                elif manifest.is_file():
                    record = json.loads(manifest.read_bytes())
                    expected = record.get('bridge_sha256') if target.engine != 'renpy' else None
                    owned = entry.is_file() and expected == hashlib.sha256(entry.read_bytes()).hexdigest()
                    result['hook_state'] = 'present' if owned else 'retained'
                else:
                    leftovers = [entry, root / '_renpylens_native/index.json']
                    if target.engine == 'renpy':
                        leftovers.extend((entry.with_suffix('.rpyc'), root / '_renpylens_semantics.zip'))
                    result['hook_state'] = 'retained' if any(p.exists() for p in leftovers) else 'absent'
                if result['hook_state'] != 'absent' and self._native_hook_in_use(target):
                    result['hook_state'] = 'in_use'
            except (OSError, ValueError, AttributeError):
                result['hook_state'] = 'unknown'
        return result

    def check_uninstall_target(self, target):
        with journal.cleanup_stage('preflight.target', game_id=target.cache_id):
            if self._native_hook_in_use(target):
                raise ValueError(tr('dialog.hook_uninstall_running', name=target.title))

    def check_uninstall_targets(self, targets):
        from injector import _game_process_snapshot
        with _game_process_snapshot():
            for target in targets:
                self.check_uninstall_target(target)

    def uninstall_target(self, target):
        with journal.cleanup_stage('uninstall.recheck', game_id=target.cache_id):
            self.check_uninstall_target(target)
        with journal.cleanup_stage('hook.uninstall', game_id=target.cache_id):
            return self._remove_game_hook(target).as_tuple()

    def _remove_game_hook(self, target) -> HookRemovalResult:
        result = uninstall_hook_result(self.engine_adapter(target.engine), target)
        if result.outcome == 'removed':
            self.jobs.submit(_collect_startup_snapshots)
        return result

    @staticmethod
    def is_running(executable):
        return is_game_running(executable)

    @journal.operation('game', 'hook.installed')
    @session_command
    def install_bridge(self):
        if not _bridge_permission.get():
            raise ServiceError('BRIDGE_INSTALL_REQUIRED', 'bridge_install_required')
        with self.state_lock:
            target, session = self.state.target, self.state.session_id
            if not target:
                raise ValueError("Select a game first")
            options = self.hook_options()
        ok, message = self.engine_adapter(target.engine).install(target, options)
        if not ok:
            raise RuntimeError(message)
        with self.state_lock:
            if self.state.session_id == session and not self.closing:
                self.state.installed = True
                self.state.config_dirty = self.hook_options() != options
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

    def deployment_allowed(self, game_id, session_id):
        return (_bridge_permission.get() and
                getattr(self, '_deployment_permissions', {}).get((game_id, session_id), True))

    def _bridge_preflight(self, operation, allowed, *, pid=None):
        if not allowed:
            requirement = self.bridge_requirement(operation, pid=pid)
            if requirement != 'ready':
                code = {'unsupported': 'UNSUPPORTED', 'restart_required': 'RESTART_REQUIRED'}.get(
                    requirement, 'BRIDGE_INSTALL_REQUIRED')
                raise ServiceError(code, requirement)

    def _admit_bridge_operation(self, allowed):
        target = self.state.target
        # Called only after preflight succeeds. A later explicit GUI command may
        # authorize this session again; unrelated sessions never share a switch.
        self._deployment_permissions = {(target.cache_id, self.state.session_id): allowed}

    def bridge_requirement(self, operation, *, pid=None):
        target = self.state.target
        if target is None:
            return 'unsupported'
        adapter = self.engine_adapter(target.engine)
        if operation == 'start_bridge' and not adapter.bridge_factory:
            return 'unsupported'
        attaching = operation in ('attach', 'attach_running', 'attach_process')
        if operation == 'start':
            attaching = bool(self.state.process and self.state.process.poll() is None
                             or is_game_running(self.state.executable))
        connected = bool(self.state.bridge and self.state.bridge.connected)
        if target.engine == 'yofu' and not connected:
            # Bridge.start refreshes the file patch with a fresh port/token.
            return 'bridge_update_required' if self.state.installed else 'bridge_install_required'
        if attaching and adapter.attach_requires_restart and not connected:
            return 'restart_required'
        # Native in-memory bridges only validate their backend. YOFU's bridge
        # installs a file hook and must follow the file deployment rules.
        file_bridge = not adapter.bridge_factory or target.engine == 'yofu'
        needs_install = file_bridge and (not attaching or adapter.install_before_attach
                                         or bool(adapter.bridge_factory))
        if needs_install:
            if not self.state.installed:
                return 'bridge_install_required'
            if self.state.config_dirty:
                return 'bridge_update_required'
        if target.engine == 'renpy' and not renpy_semantics_current(
                self.hook_options().renpy_source, renpy_hook_directory(target), socket_port=self.server.port):
            return 'bridge_update_required'
        if attaching and not adapter.attach and not adapter.bridge_factory:
            pending = self.state.process and self.state.process.poll() is None
            if not (self.translation.hook_session_ready or pending):
                return 'restart_required'
        # RPG Maker hot attach executes guest bootstrap code with filesystem
        # writes. Until that adapter offers a read-only admission it is manual.
        if attaching and target.engine in ('rpgmaker_mv', 'rpgmaker_mz'):
            return 'bridge_update_required'
        required = getattr(self, 'guest_deployment_required', None)
        if required and required():
            return 'bridge_update_required'
        return 'ready'

    @session_command
    @bridge_operation
    def attach_process(self, pid, *, allow_bridge_install=True, expected_game_id=None):
        from core.game_connection import game_target_for_process
        from process_runtime import process_ancestry
        target = game_target_for_process(pid)
        if expected_game_id is not None or not allow_bridge_install:
            selected = self.state.target
            if (not selected or expected_game_id is not None and selected.cache_id != expected_game_id
                    or target.cache_id != selected.cache_id
                    or os.path.normcase(os.path.realpath(target.exe_path)) !=
                       os.path.normcase(os.path.realpath(self.state.executable))):
                raise ServiceError('INVALID_ARGUMENT', 'PID does not belong to the selected game')
        self._bridge_preflight('attach', allow_bridge_install, pid=pid)
        if not self.state.target or os.path.normcase(target.exe_path) != os.path.normcase(self.state.executable):
            self.select_game(target.exe_path)
        elif self.state.process and self.state.process.poll() is None:
            current_pid = self.state.process.pid
            if current_pid not in process_ancestry(pid) and pid not in process_ancestry(current_pid):
                if expected_game_id is not None or not allow_bridge_install:
                    raise ServiceError('INVALID_ARGUMENT', 'PID is unrelated to the active game process')
                raise ValueError(str(tr('dialog.game_connection_active')))
        self._admit_bridge_operation(allow_bridge_install)
        self.prepare_translation()
        result = self.attach_running(pid=pid, allow_bridge_install=allow_bridge_install)
        self.state.running = True
        self.publish('game_status', {'running': True})
        return result

    @session_command
    @bridge_operation
    def start_game(self, *, allow_bridge_install=True):
        if not self.state.target:
            raise ValueError("Select a game first")
        self._bridge_preflight('start', allow_bridge_install)
        self._admit_bridge_operation(allow_bridge_install)
        self.prepare_translation()
        if ((self.state.process and self.state.process.poll() is None)
                or is_game_running(self.state.executable)):
            result = self.attach_running(allow_bridge_install=allow_bridge_install)
            self.state.running = True
            self.publish("game_status", {"running":True})
            return result
        return self.launch_selected(allow_bridge_install=allow_bridge_install)

    @journal.operation('game', 'game.attached')
    @bridge_operation
    def attach_running(self, *, pid=None, allow_bridge_install=True):
        self._bridge_preflight('attach', allow_bridge_install, pid=pid)
        self._admit_bridge_operation(allow_bridge_install)
        with self.state_lock:
            target, session, server = self.state.target, self.state.session_id, self.server
            adapter = self.engine_adapter(target.engine)
            expected = session if adapter.session_identity else ''
            renpy = target.engine == 'renpy'
            if renpy and self._renpy_control:
                expected = self._renpy_control[2]
            if server.protocol.expected_session != expected:
                server.protocol.set_expected_session(expected)
            pending = self.state.process and self.state.process.poll() is None
        self.translation.configure_flash_prefetch()
        attached = False
        if adapter.attach_requires_restart:
            if not (self.state.bridge and self.state.bridge.connected):
                raise ValueError(str(tr("dialog.rgss3_restart_required")))
        elif adapter.bridge_factory:
            self.start_bridge(attach=True, **({} if allow_bridge_install else {'allow_bridge_install': False}), **({'pid': pid} if pid is not None else {}))
        elif adapter.attach and (pid is not None or not (self.translation.hook_session_ready or
                (adapter.pending_launch_is_attached and pending)) or
                (not adapter.pending_launch_is_attached and self.state.config_dirty)):
            if adapter.install_before_attach and (not self.state.installed or self.state.config_dirty):
                self.install_bridge()
            self.translation.reset_hook_session_state()
            if target.engine in ('rpgmaker_mv', 'rpgmaker_mz'):
                with self.state_lock:
                    self._reset_connection()
                    self.state.session_id = session = uuid.uuid4().hex
                    self.state.graph_id = ''
                    self.state.config_dirty = True
                    server.protocol.set_expected_session(session)
            if renpy:
                with self.state_lock:
                    self.reading_progress.invalidate()
                    previous = (self._renpy_control, self.state.graph_id, self._applied_story,
                                self._ready_seq, self._revisioned_ready)
                    self._reset_connection()
                    self._story_session = self._expected_story_version = None
                    self.state.graph_id = ''
                    server.protocol.set_expected_session('')
            try:
                check_control_admission()
                process = adapter.attach(target, self.hook_options(), pid)
                if process is None:
                    raise ServiceError('GAME_ATTACH_FAILED', 'The game process could not be attached')
            except Exception:
                with self.state_lock:
                    if (renpy and self.state.session_id == session and self.server is server
                            and not self._renpy_control and not self.closing):
                        (self._renpy_control, self.state.graph_id, self._applied_story,
                         self._ready_seq, self._revisioned_ready) = previous
                        server.protocol.set_expected_session(expected)
                raise
            with self.state_lock:
                if self.closing or self.state.session_id != session or self.server is not server:
                    raise ServiceError('STALE_SCOPE', 'The game connection changed during attachment')
                self.state.process = process
            attached = True
        elif not (self.translation.hook_session_ready or pending):
            raise ValueError(str(tr("dialog.hook_restart_required", engine=self.state.target.engine_label)))
        if self.state.process is None:
            self.state.restored_running = True
        self.track_playtime()
        connection = self.server, self._renpy_control, self.connection_epoch
        if self.state.target.engine in {'flash_avm1', 'godot'}:
            # File hooks keep their socket while detached. Re-handshake and
            # capture the actual paused page without depending on presentation
            # availability (which was invalidated on disconnect).
            self.jobs.submit(self.send_control, 'presentation', dict(action='snapshot',
                session_id=self.state.session_id, request_id=uuid.uuid4().hex), connection=connection)
        if adapter.reading_snapshot and not attached:
            self.jobs.submit(self.send_control, 'reading_snapshot', {}, connection=connection)
        if not self.translation.hook_runtime_ready:
            self.set_status("status.waiting_dialogue")
        if not os.environ.get("WAYLAND_DISPLAY"):
            self.jobs.submit(self.show_overlay)
        if self.on_game_opened:
            self.on_game_opened()
        return {"running":True}

    @journal.operation('game', 'game.started')
    @bridge_operation
    def launch_selected(self, *, allow_bridge_install=True):
        self._bridge_preflight('launch', allow_bridge_install)
        self._admit_bridge_operation(allow_bridge_install)
        self.restart_server(self.config.get('socket_port', self.server.port))
        with self.state_lock:
            target = self.state.target
            adapter = self.engine_adapter(target.engine)
            self.reading_progress.invalidate()
            if target.engine in ('rpgmaker_mv', 'rpgmaker_mz'):
                self._reset_connection()
                self.state.session_id = uuid.uuid4().hex
                self.state.graph_id = ''
            if target.engine == 'renpy' and self._renpy_control:
                self._reset_connection()
                self._story_session = self._expected_story_version = None
                self.state.graph_id = ''
                if self.runtime_story:
                    self.runtime_story.cancel()
            self.server.protocol.set_expected_session(self.state.session_id if adapter.session_identity else '')
            install = not self.state.installed or self.state.config_dirty
        self._admit_bridge_operation(allow_bridge_install)
        self._queue_render_warmup(target, self.state.session_id)
        if (allow_bridge_install or not adapter.bridge_factory) and (install or (target.engine == 'renpy' and not renpy_semantics_current(
                self.hook_options().renpy_source, renpy_hook_directory(target), socket_port=self.server.port))):
            self.install_bridge()
        environment = None if adapter.bridge_factory else self.startup_render_environment(adapter.launch_environment(target))
        if target.engine in ('rpgmaker_mv', 'rpgmaker_mz'):
            environment = dict(environment or os.environ, RENPYLENS_RPGM_SESSION=self.state.session_id)
        return self._launch_selected(target, adapter, environment, allow_bridge_install=allow_bridge_install)

    @bridge_operation
    @state_operation
    def _launch_selected(self, target, adapter, environment, *, allow_bridge_install=True):
        self._bridge_preflight('launch', allow_bridge_install)
        spec = self.state.launch
        if adapter.bridge_factory:
            self.start_bridge(**({} if allow_bridge_install else {'allow_bridge_install': False}))
        else:
            if self.engine_adapter(self.state.target.engine).hook_startup_timeout:
                self.translation.reset_hook_session_state()
            check_control_admission()
            self.state.process = launch_game(self.state.executable,arguments=spec.arguments if spec else (),
                working_directory=spec.working_directory if spec else None,environment=environment)
            if self.state.process is None:
                self.discard_startup_render()
                raise ServiceError('GAME_LAUNCH_FAILED', 'The game process could not be started')
            elif (environment or {}).get('RENPYLENS_PENDING_STORY') == target.cache_id:
                self._prepare_story()
        timeout = self.engine_adapter(self.state.target.engine).hook_startup_timeout
        self._hook_timeout_reported = False
        self._hook_start_deadline = time.monotonic() + timeout if timeout and not self.translation.hook_session_ready else None
        deferred_records = (self._renpy_embedded(self.state.target) or
                            self._story_session == self.state.session_id or
                            self.state.target.engine in ('rpgmaker_mv', 'rpgmaker_mz'))
        if deferred_records:
            self._revoke_launch_record()
            self._launch_record = (self.state.session_id,self.state.target.cache_id,self.connection_epoch,
                                   threading.Event())
        else:
            self.library.record_launch(self.state.target.cache_id)
            self.track_playtime()
        self.state.running = True
        if deferred_records:
            self._schedule_records()
        self.set_status("status.waiting_dialogue")
        if not os.environ.get("WAYLAND_DISPLAY"):
            self.jobs.submit(self.show_overlay)
        self.publish("game_status", {"running":True})
        if not deferred_records:
            self.publish("games",self.cache.list_saved_games(with_targets=True))
        if self.state.process is not None and self.on_game_opened:
            self.on_game_opened()
        return {"running":True}

    def _renpy_embedded(self,target):
        return (target and target.engine=='renpy' and self.prepare_renpy_render is not None
                and self.config.get('translation_presentation_modes',{}).get(target.cache_id)=='embedded')

    def _can_prepare_story(self, target):
        story = self.runtime_story
        return story is not None and (story.supported(target) or story.can_prepare(target))

    def _queue_render_warmup(self, target, session):
        if not self._renpy_embedded(target):
            return
        previous = self._warm_job
        if previous and previous[0] == session and not previous[1].done():
            return
        self._warm_job = session, self.jobs.submit(self._warm_render_pack, target, session)

    def _warm_render_pack(self, target, session):
        from renpylens_semantics.renpy_adapter import graph_id_for
        try:
            if self.closing or self.state.session_id != session or self.state.target != target:
                return
            if self._can_prepare_story(target) and self.runtime_story.authorize():
                # Verify while the user is still in the library. Launch only
                # consumes a completed, matching verifier; it never guesses.
                # A new installation has no guest index until install_bridge;
                # that must not postpone content verification until hook.ready.
                future = self._prepare_story()
                if future is not None:
                    future.result()
            graph = graph_id_for(target.content_dir)
            if self.state.session_id == session and not self.closing:
                self._warm_graph = session, graph
                snapshot = self.prepare_renpy_render(graph)
                if snapshot and self.state.session_id == session:
                    journal.emit('translation', 'presentation.pack_warmed',
                                 graph_id=graph, unit_count=len(snapshot['units']))
        except Exception as error:
            journal.exception('translation','presentation.pack_warm_failed',error)

    def _stop_story(self):
        endpoint = self._story_guest
        generation = self._renpy_attach_generation
        self._reset_connection()
        self._story_session = self._expected_story_version = None
        self._startup_story = None
        if self.runtime_story:
            self.runtime_story.cancel()
        if endpoint and endpoint[2] and generation:
            if self.closing:
                return self.server.port, endpoint, generation
            self.jobs.submit(self._detach_story, self.server.port, endpoint, generation)

    def _detach_story(self, port, endpoint, generation):
        from core.hook_transport import send_control
        with self.state_lock:
            if self._renpy_control and self._renpy_control[2] == endpoint[2]:
                return
        send_control(port, 'story_scope', dict(detach=True, session_id=endpoint[2],
                                              connection_generation=generation), control_port=endpoint[1])

    def _reset_connection(self):
        self._revoke_launch_record()
        self.connection_epoch += 1
        self._rpgmaker_control = None
        self._rpgmaker_hook_ready = False
        self._renpy_attach_generation = None
        self._ready_seq = -1
        self._revisioned_ready = False
        self._renderer_ready = None
        self._renpy_control = self._applied_story = self._requested_story = None
        self._story_guest = self._story_baseline = self._retired_story = None
        self._renpy_presentation_ready = False
        self._story_preparing = self._story_sending = None
        self._early_story_ready.clear()
        self._scope_retry_at = None
        self._story_sent = False

    def _prepare_story(self):
        target, session = self.state.target, self.state.session_id
        self._story_session = session
        expected = self._expected_story_version
        epoch = self.connection_epoch
        def verified():
            with self.state_lock:
                current = self.state.target
                active = (self._story_session == session and self.connection_epoch == epoch
                        and expected == self._expected_story_version and not self.closing and current
                        and (current.cache_id, current.content_dir) == (target.cache_id, target.content_dir))
            if active:
                self.update_story_scope(connection_epoch=epoch)
                if self.on_story_verified:
                    self.jobs.submit(self.on_story_verified)
        return self.runtime_story.prepare(target, (session, epoch), verified, expected)

    def startup_render_environment(self, environment):
        target=self.state.target
        self._startup_story = None
        self.discard_startup_render()
        self.jobs.submit(_collect_startup_snapshots)
        if not target or target.engine not in ('renpy','rpgmaker_mv','rpgmaker_mz'):
            return environment
        started=time.perf_counter()
        try:
            if target.engine != 'renpy':
                return self._rpgmaker_startup_environment(environment)
            if self.runtime_story and self.runtime_story.supported(target) and self.runtime_story.authorize():
                descriptor = self.runtime_story.launch_descriptor(target,self.config,self.cache.characters)
                if descriptor:
                    descriptor = dict(descriptor,visible_port=self.server.visible_port)
                    self._startup_story = descriptor
                    result = dict(os.environ if environment is None else environment)
                    result.pop('RENPYLENS_PENDING_STORY',None)
                    result.pop('RENPYLENS_STARTUP_RENDER',None)
                    return {**result,'RENPYLENS_STORY_RUNTIME':json.dumps(descriptor,ensure_ascii=True,separators=(',',':')),
                            'RENPYLENS_LIVE_PAGE_PROTOCOL':'2','RENPYLENS_VISIBLE_PAGE_REVISION':'1'}
                return {**(os.environ if environment is None else environment),
                        'RENPYLENS_PENDING_STORY':target.cache_id,
                        'RENPYLENS_LIVE_PAGE_PROTOCOL':'2', 'RENPYLENS_VISIBLE_PAGE_REVISION':'1'}
            if not self._renpy_embedded(target):
                return environment
            warm = self._warm_graph
            graph = warm[1] if warm and warm[0] == self.state.session_id else None
            prepare = getattr(self, 'prepare_renpy_launch', None)
            if prepare is not None:
                if graph is None:
                    from renpylens_semantics.renpy_adapter import graph_id_for
                    graph = graph_id_for(target.content_dir)
                snapshot = prepare(graph)
            elif graph is not None:
                snapshot = self.prepare_renpy_render(graph)
            else:
                return environment
            if not snapshot:return environment
            if snapshot['game_id']!=target.cache_id or snapshot['target_lang']!=self.config['target_lang']:
                return environment
            nonce = uuid.uuid4().hex
            owned = dict(snapshot, _snapshot_owner=dict(id=nonce, executable=target.exe_path,
                         producer_started=psutil.Process().create_time()))
            encoded = _encode_startup_render(owned)
            digest = hashlib.sha256(encoded).hexdigest()
            path = Path(tempfile.gettempdir()) / f'renpylens-render-v1-{os.getpid()}-{digest}-{nonce}.json'
            with path.open('xb') as stream:
                self._startup_render_file = path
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

    def _prepare_content_graph(self, target):
        prepare = getattr(self, 'prepare_content_graph', None)
        if prepare is not None:
            return prepare(target)
        direct = getattr(self.translation, 'prepare_content_graph', None)
        return direct(target) if callable(direct) else None

    def _rpgmaker_startup_environment(self, environment):
        target = self.state.target
        graph = 'startup:' + self.state.session_id
        prepare = getattr(self, 'prepare_rpgmaker_render', None)
        if prepare is not None:
            snapshot = prepare(target, graph)
        else:
            if not self._prepare_content_graph(target):
                return environment
            packs = getattr(self.translation, '_startup_render_packs', None)
            if packs is None:
                return environment
            snapshot = packs.prepare(graph)
        if not snapshot or not snapshot.get('persistent_scope'):
            return environment
        nonce = uuid.uuid4().hex
        binding = dict(host_session=self.state.session_id,nonce=nonce,requires_online_mode=True)
        owned = dict(snapshot, startup_version=1, lease_binding=binding,
                     _snapshot_owner=dict(id=nonce,executable=target.exe_path,
                                          producer_started=psutil.Process().create_time()))
        encoded = json.dumps(owned,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode('ascii')
        checksum = hashlib.sha256(encoded).hexdigest()
        path = Path(tempfile.gettempdir()) / f'renpylens-render-v1-{os.getpid()}-{checksum}-{nonce}.json'
        descriptor = dict(version=1,path=str(path),byte_length=len(encoded),sha256=checksum,nonce=nonce,
                          persistent_scope=snapshot['persistent_scope'],lease_binding=binding,
                          wire_graph_binding='online-full-replace',native_write_check=True)
        with path.open('xb') as stream:
            self._startup_render_file = path
            stream.write(encoded)
        journal.emit('translation','presentation.startup_staged',engine=target.engine,
                     unit_count=len(snapshot['units']),requires_online_mode=True)
        return {**(os.environ if environment is None else environment),
                'RENPYLENS_STARTUP_RENDER':str(path),
                'RENPYLENS_STARTUP_DESCRIPTOR':json.dumps(descriptor,ensure_ascii=True,separators=(',',':'))}

    def update_story_scope(self, *, connection_epoch=None):
        story = self.runtime_story
        if story is None or not story.authorize():
            return
        with self.state_lock:
            active, endpoint = story.active, self._renpy_control
            if (self.closing or not (active and endpoint and self.state.target and endpoint[2])
                    or endpoint != self._story_guest or not self._renpy_presentation_ready
                    or active[0] != self.state.target.cache_id
                    or endpoint[0] != self.state.session_id
                    or connection_epoch is not None and connection_epoch != self.connection_epoch):
                return
            if self._expected_story_version and active[1] != self._expected_story_version:
                story.cancel()
                return
            connection = self.server, endpoint, self.connection_epoch
            settings = dict(self.config)
            preparing = self._story_preparing = object()
        try:
            self._prepare_story_request(story, active, connection, settings, preparing,
                                        deduplicate=connection_epoch is not None)
        finally:
            with self.state_lock:
                if self._story_preparing is preparing:
                    self._story_preparing = None

    def _prepare_story_request(self, story, active, connection, settings, preparing, *, deduplicate):
        endpoint = connection[1]
        # Bootstrap can read the clear epoch and locale labels. It never
        # waits for cold faces or the character repository.
        try:
            descriptor = story.bootstrap(settings, fonts=False)
        except TypeError:
            if story.active is not active:
                return
            raise
        if descriptor.get('labels'):
            from fonts import embedded_config
            from fonts.presentation import ready_default_fonts
            descriptor['fonts'] = ready_default_fonts(embedded_config(settings, active[0]), active[0])
        if not story.matches(descriptor['scope'], self.config):
            return
        request = dict(descriptor, visible_port=connection[0].visible_port, session_id=endpoint[2],
                       connection_generation=self._renpy_attach_generation)
        launch = getattr(self,'_startup_story',None)
        if (launch and tuple(launch['scope']) == tuple(request['scope'])
                and all(launch.get(key) == request.get(key) for key in
                        ('root','verified','graphs','clear_epoch','labels','visible_port'))):
            # The Hook treats an identical scope revision as confirmation and
            # retains its already warm index/widgets. Only the runtime session
            # is added here after the guest has announced its identity.
            request['scope_revision'] = launch['scope_revision']
            request['character_names'] = launch.get('character_names',{})
        request.setdefault('scope_revision', time.time_ns())
        with self.state_lock:
            if (self.closing or self._story_preparing is not preparing or story.active is not active
                    or connection != (self.server, self._renpy_control, self.connection_epoch)):
                return
            previous = self._requested_story or self._applied_story
            if (deduplicate and previous and all(previous.get(key) == value
                    for key, value in request.items() if key not in ('scope_revision', 'fonts'))):
                return
            self._requested_story = request
            self._retired_story = None
            self._story_sending = None
            self._early_story_ready.clear()
            self._story_sent = False
            self._scope_attempts = 0
            self._scope_retry_at = None
        self._send_story_request(request)

    def _prepare_story_names(self, request, epoch):
        if self.config.get('keep_original_names', False):
            return
        scope = request['scope']
        with self.state_lock:
            if (self.closing or epoch != self.connection_epoch or not self._applied_story
                    or self._applied_story['scope'] != scope or self.state.graph_id != scope[2]
                    or self.state.session_id != self._renpy_control[0]):
                return
        try:
            if self.runtime_story.matches(scope, self.config):
                # The live name path rechecks the cache scope after reading
                # profiles and republishes only the matching visible page.
                self.translation.interface_names_changed(scope[0])
        except Exception as error:
            journal.exception('translation', 'presentation.name_index_prepare_failed', error)

    def _send_story_request(self, expected=None):
        authorized = self.runtime_story.authorize()
        with self.state_lock:
            request = self._requested_story
            if not request or expected is not None and request is not expected or self._story_sending is request:
                return
            if (self.closing or not authorized or not self._renpy_control
                    or self._renpy_control != self._story_guest or not self._renpy_presentation_ready):
                self._requested_story = self._scope_retry_at = None
                return
            if self._scope_attempts >= 4:
                self._retired_story = request if self._story_sent else None
                self._requested_story = self._scope_retry_at = None
                journal.emit('game', 'story.scope_delivery', level='WARNING', sent=self._story_sent,
                             attempt=self._scope_attempts, connection_epoch=self.connection_epoch)
                return
            connection = self.server, self._renpy_control, self.connection_epoch
            self._story_sending = request
            self._scope_retry_at = None
            self._scope_attempts += 1
            attempt = self._scope_attempts
        try:
            success, _ = self.send_control('story_scope', request, connection=connection)
        except Exception as error:
            success = False
            journal.exception('game', 'story.scope_send_failed', error)
        with self.state_lock:
            if self._story_sending is not request:
                return
            self._story_sending = None
            witnesses = tuple(self._early_story_ready.values()) if success else ()
            self._early_story_ready.clear()
            self._story_sent |= success
            if self._requested_story is request:
                self._scope_retry_at = time.monotonic() + attempt
        for message in witnesses:
            self.receive_message(message)

    def discard_startup_render(self):
        if self._startup_render_file is None:return
        try:self._startup_render_file.unlink(missing_ok=True)
        except OSError:return
        self._startup_render_file=None

    @bridge_operation
    def start_bridge(self, *, attach=False, pid=None, allow_bridge_install=True):
        self._bridge_preflight('start_bridge', allow_bridge_install, pid=pid)
        self._bridge_preflight('attach' if attach else 'launch', allow_bridge_install, pid=pid)
        self._admit_bridge_operation(allow_bridge_install)
        if self.state.bridge and self.state.bridge.connected:
            return
        self.close_bridge()
        if allow_bridge_install and (not self.state.installed or self.state.config_dirty):
            self.install_bridge()
        self.translation.reset_hook_session_state()
        def receive(packet):
            with self.state_lock:
                if self.closing or self.state.bridge is not bridge:
                    return
                engine, protocol = self.state.target.engine, self.server.protocol
                session, graph = self.state.session_id, self.state.graph_id
            if packet["type"] == "bridge_error":
                self._receive_message(dict(packet,engine=engine,session_id=session,graph_id=graph))
            else:
                protocol.receive_packet(json.dumps(packet,ensure_ascii=False).encode("utf-8"), native_bridge=True)
        check_control_admission()
        bridge = self.engine_adapter(self.state.target.engine).bridge_factory(
            self.state.target, self.state.session_id, receive, self.config.get('prefetch_count', 10))
        self.state.bridge = bridge
        spec = self.state.launch
        try:
            check_control_admission()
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
                if self._scope_retry_at is not None and time.monotonic() >= self._scope_retry_at:
                    self._scope_retry_at = None
                    self.jobs.submit(self._send_story_request, self._requested_story)
                if (self._renpy_embedded(self.state.target) or self.state.target
                        and self.state.target.engine in ('rpgmaker_mv', 'rpgmaker_mz')):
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
                self._stop_story()
                self.reading_progress.invalidate()
                if self.state.target and self.state.target.engine in ('renpy','rpgmaker_mv','rpgmaker_mz'):
                    self.server.protocol.set_expected_session(uuid.uuid4().hex)
                self.state.restored_running = False
                self.close_bridge()
                self.state.process = None
                self.state.running = False
                self.discard_startup_render()
                self._hook_start_deadline = None
                # Archive the final live projection while its graph and
                # accepted write scopes still belong to this session.
                try:
                    self.on_exit()
                finally:
                    self.translation.reset_hook_session_state()
                self.set_status("status.game_exited_bulk" if self.task_active() else "status.game_exited")
                self.publish("game_status", {"running":False})
                journal.emit("game", "game.exited", game_id=self.cache.game_id, exit_code=exit_code)

    def _schedule_records(self):
        if self.closing or (self._records_job and not self._records_job.done()):
            return
        self._records_job=self.jobs.submit(self._write_session_records)

    def _revoke_launch_record(self):
        launch = getattr(self, '_launch_record', None)
        if launch:
            launch[3].set()
            self._launch_record = None

    def _write_session_records(self):
        if self.closing or self.cancelled is not None and self.cancelled.is_set():
            return
        launch=self._launch_record
        try:
            if launch:
                def current():
                    return (self._launch_record is launch and self.state.running
                            and (launch[0], launch[2]) == (self.state.session_id, self.connection_epoch))
                if not current():
                    return
                token = call_cancelled.set(CancellationSignal(call_cancelled.get(),launch[3]))
                try:
                    self.library.record_launch(launch[1])
                finally:
                    call_cancelled.reset(token)
                if current():
                    self.track_playtime()
                games = self.cache.list_saved_games(with_targets=True)
                with self.state_lock:
                    if (not self.closing and current()
                            and self.state.target and self.state.target.cache_id == launch[1]):
                        self.publish('games', games)
                    if self._launch_record is launch:
                        self._revoke_launch_record()
            self.playtime.tick()
            self.reading_progress.flush()
        except (sqlite3.OperationalError, ServiceError) as error:
            if isinstance(error,ServiceError):
                if error.code == 'CANCELLED' and launch and launch[3].is_set():
                    return
                if error.code in ('PLUGIN_STOPPED','CANCELLED','SERVICE_UNAVAILABLE') and (
                        self.closing or self.cancelled is not None and self.cancelled.is_set()):
                    return
                if error.code != 'STORAGE_UNAVAILABLE':
                    if not self.closing:journal.exception('game','game.session_records_failed',error)
                    return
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

    @session_command
    @state_operation
    @journal.operation('game', 'hook.uninstalled')
    def uninstall_bridge(self, game_id=None):
        if game_id is not None and (not self.state.target or self.state.target.cache_id != game_id):
            from renpylens_sdk.contracts import ServiceError
            raise ServiceError('STALE_SCOPE', 'The selected game changed')
        if not self.state.target:
            raise ValueError("Select a game first")
        self.check_uninstall_target(self.state.target)
        self.close_bridge()
        self._hook_start_deadline = None
        result = self._remove_game_hook(self.state.target)
        if result.outcome == 'failed':
            raise RuntimeError(result.message)
        self._stop_story()
        self.discard_startup_render()
        self.state.installed = False
        self.translation.reset_hook_session_state()
        return {'message':result.message, 'game_hook':self.hook_cleanup_status()}
