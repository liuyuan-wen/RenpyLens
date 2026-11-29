"""Shared runtime: select the role before importing any GUI dependencies."""
from __future__ import annotations
import sys


def main(arguments=None):
    args = list(sys.argv[1:] if arguments is None else arguments)
    if args == ['--prepare-profile']:
        from profile_migration import prepare_profile
        sys.stdout.reconfigure(encoding='utf-8')
        print(prepare_profile())
        return 0
    if len(args) == 2 and args[0] == '--prepare-profile-interactive':
        from pathlib import Path
        from desktop_runtime.profile_recovery import prepare_interactively
        prepared = prepare_interactively()
        if prepared is None:
            return 2
        Path(args[1]).write_text(str(prepared), encoding='utf-8')
        return 0
    if not args:
        raise SystemExit("Launch RenpyLens with the desktop host (pnpm desktop dev)")
    if args[0] == "--renpylens-plugin-worker":
        from plugin_worker import main as worker
        return worker(args[1:])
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
    import os
    import socket
    import threading
    import traceback
    from renpylens_sdk.rpc import RpcPeer, send, request_cancelled
    from renpylens_sdk.contracts import call_cancelled, ServiceError
    port, token = arguments
    sock = socket.create_connection(("127.0.0.1",int(port)),timeout=15)
    send(sock,{"token":token,"protocol_version":1})
    sock.settimeout(None)
    ready = threading.Event()
    holder = {}
    settings_recovery = {}
    def handle(method, params):
        while not ready.wait(.1):
            if request_cancelled.get().is_set() or peer.closed.is_set():
                raise ServiceError("CANCELLED", "Request cancelled")
        from protocol_generated import validate_request, validate_result
        from core import logging as journal
        import uuid
        cancellation = call_cancelled.set(request_cancelled.get())
        try:
            with journal.scope(operation_id=uuid.uuid4().hex,operation=method):
                try:
                    params = validate_request(method,params)
                    if request_cancelled.get().is_set():
                        raise ServiceError('CANCELLED','Request cancelled')
                    result = holder["core"].dispatch(method,params)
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
    peer = RpcPeer(sock,handle,on_event=on_event,describe_error=describe, slow_methods={
        'games.media.image','games.media.search','games.media.bind','games.cover','games.set_cover',
        'games.add','games.details','games.delete','games.delete_all','games.works.delete',
        'games.select','games.activate','games.launch','games.start','games.attach','games.pick_window',
        'games.install_bridge','games.uninstall_bridge','games.versions.link','games.versions.unlink',
        'translation.models','translation.test','translation.trial','translation.plus_trial','translation.key_info',
        'translation.expiry','translation.retranslate','texts.retranslate',
        'updates.check','ocr.models','ocr.vision_models','ocr.preview.recognize','ocr.preview.translate',
        'plugins.install','plugins.reload','plugins.uninstall','plugins.web_call','plugins.command'})
    original_stdout, original_stderr = sys.stdout, sys.stderr
    from core import logging as journal
    from plugin_runtime.diagnostics import diagnostics
    diagnostics.sink = journal
    journal.set_emergency_stream(original_stderr)
    restore_exception_hooks = journal.install_exception_hooks()
    journal.register_secrets(token, sensitive=True)
    forwarder = journal.Forwarder(lambda batch: peer.notify("logs.ingest", batch))
    def publish(method, params):
        if method == "log":
            forwarder.append(params)
            return
        if not peer.closed.is_set():
            try:
                peer.notify(method,params)
            except OSError:
                if not peer.closed.is_set():
                    raise
    try:
        journal.configure({}, lambda item: publish("log", item))
        sys.stdout = sys.stderr = journal.LogStream()
        from config import load_config
        def record_recovery(path, from_backup):
            settings_recovery.update(path=path, from_backup=from_backup)

        values = load_config(on_recovery=record_recovery)
        journal.configure(values, lambda item: publish("log", item))
        journal.emit("system", "core.initializing")
        from core.application import ApplicationCore
        from desktop_runtime.overlay_host import OverlayProcess
        holder["core"] = ApplicationCore(config=values, publish=publish,
                                          host_call=lambda method,params:peer.call(method,params),
                                          overlay_factory=OverlayProcess)
        try:
            restored_view = holder['core'].restore_session()
        except (OSError,ValueError,KeyError) as error:
            journal.exception("system", "session.restore_failed", error)
            restored_view = None
        journal.emit("system", "session.restored", restored=bool(restored_view))
        state = holder["core"].initial_state()
        if settings_recovery:
            state['settings_recovery'] = settings_recovery
        peer.notify("ready",{**state,"restored_view":restored_view})
        ready.set()
        try:holder['core'].dispatch('diagnostics.snapshot', {})
        except Exception as error:journal.exception('system','diagnostics.snapshot_failed',error)
        peer.closed.wait()
    except Exception as error:
        journal.exception("system", "core.initialization_failed", error)
        return 1
    finally:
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
    raise SystemExit(main())
