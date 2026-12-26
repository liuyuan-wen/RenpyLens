"""Shared runtime: select the role before importing any GUI dependencies."""
from __future__ import annotations
import sys
from threading import Lock


SESSION_CONTROL = frozenset({
    'games.select', 'games.activate', 'games.launch', 'games.start', 'games.attach', 'games.disconnect',
    'games.cancel_window_pick',
})


def core_rpc_peer(sock, handler, *, background_methods, **options):
    """Reserve reader admission and worker capacity for session controls."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import BoundedSemaphore
    from renpylens_sdk.rpc import RpcPeer

    class CoreRpcPeer(RpcPeer):
        def __init__(self):
            self._background = ThreadPoolExecutor(max_workers=4, thread_name_prefix='rpc-background')
            self._background_slots = BoundedSemaphore(32)
            super().__init__(sock, handler, slow_methods=SESSION_CONTROL, **options)

        def _dispatch(self, message, cancelled, capacity):
            if message['method'] not in background_methods:
                return super()._dispatch(message, cancelled, capacity)
            try:
                with self._lock:
                    if not self.closed.is_set() and self._background_slots.acquire(blocking=False):
                        self._background.submit(super()._dispatch, message, cancelled, self._background_slots)
                        return
                    self._incoming.pop(message['id'], None)
                if not self.closed.is_set():
                    self._send({'kind':'response', 'id':message['id'], 'error':'Request queue is full'})
            finally:
                capacity.release()

        def close(self):
            super().close()
            self._background.shutdown(wait=False, cancel_futures=True)

    return CoreRpcPeer()


class DesktopPublisher:
    def __init__(self, peer, logs):
        self.peer, self.logs = peer, logs
        self._interest = (0, frozenset())
        self._lock = Lock()

    def set_plugin_events(self, revision, names):
        with self._lock:
            if revision > self._interest[0]:
                self._interest = (revision, frozenset(names))

    def wants_plugin_event(self, name):
        return name in self._interest[1] and not self.peer.closed.is_set()

    def __call__(self, method, params):
        if method == 'log':
            self.logs.append(params)
            return
        if method == 'plugins.event':
            # Keep a send and the subscription update ordered on this peer.
            with self._lock:
                if self.wants_plugin_event(params['name']):
                    from plugin_runtime.runtime import public_event_snapshot
                    payload = public_event_snapshot(params['name'], params['payload'])
                    self._notify(method, {**params, 'payload': payload})
            return
        self._notify(method, params)

    def _notify(self, method, params):
        if not self.peer.closed.is_set():
            try:
                self.peer.notify(method, params)
            except OSError:
                if not self.peer.closed.is_set():
                    raise


def main(arguments=None):
    args = list(sys.argv[1:] if arguments is None else arguments)
    if args == ['--prepare-profile']:
        from profile_migration import prepare_profile
        sys.stdout.reconfigure(encoding='utf-8')
        print(prepare_profile())
        return 0
    if len(args) == 2 and args[0] == '--prepare-profile-interactive':
        from pathlib import Path
        import traceback
        reply = Path(args[1])
        failure = reply.with_suffix('.error')
        previous_hook = sys.excepthook
        def report_failure(kind, error, trace):
            failure.write_text(''.join(traceback.format_exception(kind, error, trace)), encoding='utf-8')
            if sys.stderr is not None:
                previous_hook(kind, error, trace)
            widgets = sys.modules.get('PyQt5.QtWidgets')
            app = widgets.QApplication.instance() if widgets else None
            if app is not None:
                app.exit(1)
        sys.excepthook = report_failure
        try:
            from desktop_runtime.profile_recovery import prepare_interactively
            prepared = prepare_interactively()
        except Exception:
            report_failure(*sys.exc_info())
            return 1
        finally:
            sys.excepthook = previous_hook
        if failure.exists():
            return 1
        if prepared is None:
            return 2
        reply.write_text(str(prepared), encoding='utf-8')
        return 0
    if not args:
        raise SystemExit("Launch RenpyLens with the desktop host (pnpm desktop dev)")
    if args[0] == "--renpylens-plugin-worker":
        import plugin_worker
        from plugin_runtime.external import WorkerRpcPeer
        plugin_worker.RpcPeer = WorkerRpcPeer
        return plugin_worker.main(args[1:])
    if args[0] == "--compile-render-pack":
        from core.render_pack_compiler import main as compiler
        return compiler(args[1:])
    if args[0] == "--overlay":
        from desktop_runtime.overlay_worker import main as overlay
        return overlay(args[1:])
    if args[0] == "--core":
        return run_core(args[1:])
    raise SystemExit("Unknown runtime role")


def run_core(arguments):
    import time
    started = time.perf_counter()
    import os
    import socket
    import threading
    import uuid
    from renpylens_sdk.rpc import send, request_cancelled
    from renpylens_sdk.contracts import call_cancelled, ServiceError
    port, token = arguments
    sock = socket.create_connection(("127.0.0.1",int(port)),timeout=15)
    send(sock,{"token":token,"protocol_version":1})
    sock.settimeout(None)
    ready = threading.Event()
    holder = {}
    connection_owner = uuid.uuid4().hex
    draft_guard = Lock()
    closing = False
    settings_recovery = {}
    stages = {name: threading.Event() for name in ('library_ready', 'launch_ready')}
    startup_routes = {}
    raw_launch_ns = os.environ.get('RENPYLENS_LAUNCH_CLOCK_NS', '')
    launched = int(raw_launch_ns) / 1_000_000_000 if (
        raw_launch_ns.isascii() and raw_launch_ns.isdecimal() and len(raw_launch_ns) <= 20) else 0

    def announce_stage(core, stage):
        holder['core'] = core
        stamp = time.perf_counter()
        timing = {'monotonic_ms':round(stamp*1000)}
        if 0 < launched <= started:
            timing['launcher_ms'] = round((stamp-launched)*1000)
        peer.notify(stage, timing)
        stages[stage].set()
        journal.emit('system', 'core.'+stage, **timing)

    publish = DesktopPublisher(None, None)
    def handle(method, params):
        if method == '__desktop.plugin_events':
            publish.set_plugin_events(params['revision'], params['names'])
            return None
        while not ready.is_set():
            stage = startup_routes.get(method)
            if stage and stages[stage].is_set():
                break
            if request_cancelled.get().is_set() or peer.closed.is_set():
                raise ServiceError("CANCELLED", "Request cancelled")
            (stages[stage] if stage else ready).wait(.05)
        if method == '__desktop.locale':
            core = holder['core']
            locale = core.dispatch('locale.get', {})
            if core.application is not None:
                locale = {**locale, 'status': core.application.status_text()}
            return locale
        if method == '__desktop.update_prepare':
            if set(params) != {'job_id'} or not isinstance(params['job_id'], str):
                raise ServiceError('INVALID_VALUE', 'Invalid update job')
            return holder['core'].updates.prepare(params['job_id'])
        if method == '__desktop.update_release':
            holder['core'].updates.release_gate()
            return holder['core'].restore_session()
        from protocol_generated import validate_request, validate_result
        from core import logging as journal
        cancellation = call_cancelled.set(request_cancelled.get())
        try:
            with journal.scope(operation_id=uuid.uuid4().hex,operation=method):
                try:
                    params = validate_request(method,params)
                    if request_cancelled.get().is_set():
                        raise ServiceError('CANCELLED','Request cancelled')
                    if method == 'texts.draft_state':
                        from core.workbench_drafts import WorkbenchDraftRegistry
                        # RPC workers may still be running during peer teardown.
                        with draft_guard:
                            core = holder.get('core')
                            if core is None or closing or peer.closed.is_set():
                                raise ServiceError('CANCELLED', 'Connection unavailable')
                            drafts = core.host.components.setdefault(
                                'workbench_drafts', WorkbenchDraftRegistry())
                            drafts.update_state(
                                connection_owner, editor_id=params['editor_id'],
                                game_id=params['game_id'], target_lang=params['target_lang'],
                                entry_id=params['id'], expected_version=params['expected_version'],
                                revision=params['revision'], dirty=params['dirty'],
                                editing=params.get('editing', False))
                        return validate_result(method, None)
                    core = holder['core']
                    result = core.dispatch(method,params) if ready.is_set() else core.dispatch_startup(method, params)
                    if method == 'state.get' and settings_recovery:
                        result = {**result, 'settings_recovery': settings_recovery}
                    return validate_result(method, result)
                except Exception as error:
                    journal.exception('system','core.command_failed',error)
                    raise
        finally:
            call_cancelled.reset(cancellation)
    def describe(error):
        from core.errors import describe_error
        return describe_error(error)
    def on_event(method, params):
        if method == 'diagnostics.capture':
            from core import logging as journal
            journal.set_capture(params)
    peer = core_rpc_peer(sock,handle,on_event=on_event,describe_error=describe, background_methods={
        'games.media.image','games.media.search','games.media.bind','games.cover','games.set_cover',
        'games.add','games.details','games.delete','games.delete_all','games.works.delete',
        'games.pick_window',
        'games.install_bridge','games.uninstall_bridge','games.versions.link','games.versions.unlink',
        'translation.models','translation.test','translation.trial','translation.plus_trial','translation.key_info',
        'translation.expiry','translation.retranslate','texts.retranslate',
        'updates.check','updates.online_check','ocr.models','ocr.vision_models','ocr.preview.recognize','ocr.preview.translate',
        'plugins.install','plugins.reload','plugins.uninstall','plugins.web_call','plugins.command'})
    original_stdout, original_stderr = sys.stdout, sys.stderr
    from core import logging as journal
    from plugin_runtime.diagnostics import diagnostics
    diagnostics.sink = journal
    journal.set_emergency_stream(original_stderr)
    restore_exception_hooks = journal.install_exception_hooks()
    journal.register_secrets(token, sensitive=True)
    forwarder = journal.Forwarder(lambda batch: peer.notify("logs.ingest", batch))
    publish.peer, publish.logs = peer, forwarder
    try:
        journal.configure({}, lambda item: publish("log", item))
        sys.stdout = sys.stderr = journal.LogStream()
        checkpoint = journal.startup_step('runtime_connect', started)
        from config import load_config
        def record_recovery(path, from_backup):
            settings_recovery.update(path=path, from_backup=from_backup)

        values = load_config(on_recovery=record_recovery)
        journal.configure(values, lambda item: publish("log", item))
        checkpoint = journal.startup_step('configuration', checkpoint)
        journal.emit("system", "core.initializing", monotonic_ms=round(checkpoint*1000))
        from core.application import ApplicationCore, STARTUP_ROUTES
        from desktop_runtime.overlay_host import OverlayProcess
        startup_routes = STARTUP_ROUTES
        journal.startup_step('core_imports', checkpoint)
        holder["core"] = ApplicationCore(config=values, publish=publish,
                                          host_call=lambda method,params:peer.call(method,params),
                                          overlay_factory=OverlayProcess, on_startup_stage=announce_stage,
                                          startup_cancel=peer.closed)
        checkpoint = time.perf_counter()
        try:
            restored_view = holder['core'].restore_session() if not stages['launch_ready'].is_set() else None
        except (OSError,ValueError,KeyError) as error:
            journal.exception("system", "session.restore_failed", error)
            restored_view = None
        journal.emit("system", "session.restored", restored=bool(restored_view))
        holder['core'].advance_startup(handoff_complete=True)
        checkpoint = journal.startup_step('restore_session', checkpoint)
        state = holder["core"].initial_state()
        if settings_recovery:
            state['settings_recovery'] = settings_recovery
        peer.notify("ready",{**state,"restored_view":restored_view})
        notified = journal.startup_step('initial_state_and_notify', checkpoint)
        # Python 3.11+ perf_counter is shared by local processes on supported
        # desktops. Never subtract a Rust Instant or a guest clock from it.
        if 0 < launched <= started:
            journal.emit('system', 'core.launcher_timing',
                         launcher_to_runtime_ms=round((started-launched)*1000),
                         launcher_to_ready_ms=round((notified-launched)*1000))
        ready.set()
        try:holder['core'].dispatch('diagnostics.snapshot', {})
        except Exception as error:journal.exception('system','diagnostics.snapshot_failed',error)
        peer.closed.wait()
    except Exception as error:
        journal.exception("system", "core.initialization_failed", error)
        return 1
    finally:
        with draft_guard:
            closing = True
            core = holder.get('core')
            if core is not None:
                drafts = core.host.components.get('workbench_drafts')
                if drafts is not None:
                    drafts.clear_connection(connection_owner)
        if "core" in holder:
            try:
                holder["core"].close()
            except Exception as error:
                journal.exception("system", "core.shutdown_failed", error)
        journal.flush_repeats()
        forwarder.close()
        peer.close()
        sys.stdout, sys.stderr = original_stdout, original_stderr
        restore_exception_hooks()
    return 0


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    raise SystemExit(main())
