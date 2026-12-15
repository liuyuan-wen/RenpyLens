"""The only new desktop process which imports Qt."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock


class OcrFrameSender:
    """Keep one sending frame and one replacement for each capture priority."""

    def __init__(self, send, failed, receipt=None):
        self.send, self.failed, self.receipt = send, failed, receipt
        self._lock = Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ocr-frame')
        self._running = False
        self._automatic = self._manual = None
        self._revision = 0
        self._closed = False

    def offer(self, params, prerequisite=None, *, generation=None):
        with self._lock:
            if self._closed:
                return
            frame = self._revision, params, prerequisite, generation
            replaced = self._automatic, self._manual if not params.get('_automatic_capture') else None
            if params.get('_automatic_capture'):
                self._automatic = frame
            else:
                self._manual = frame
                self._automatic = None
            if not self._running:
                self._running = True
                self._pool.submit(self._drain)
        for old in replaced:
            self._acknowledge(old, 'replaced')

    def _acknowledge(self, frame, status):
        if self.receipt is not None and frame is not None:
            _, params, _, generation = frame
            self.receipt((params['session_id'], generation, params['frame_id'], status))

    def pending_frames(self):
        with self._lock:
            return int(self._automatic is not None) + int(self._manual is not None)

    def invalidate(self):
        with self._lock:
            self._revision += 1
            replaced = self._automatic, self._manual
            self._automatic = self._manual = None
        for old in replaced:
            self._acknowledge(old, 'replaced')

    def _current(self, revision):
        with self._lock:
            return not self._closed and revision == self._revision

    def _drain(self):
        while True:
            with self._lock:
                frame = self._manual or self._automatic
                if frame is None:
                    self._running = False
                    return
                if self._manual is not None:
                    self._manual = None
                else:
                    self._automatic = None
            revision, params, prerequisite, _ = frame
            status = 'replaced'
            try:
                if self._current(revision):
                    region = prerequisite.result() if prerequisite is not None else None
                    if self._current(revision):
                        result = (self.send(params) if (region or {}).get('accepted') is not False else None)
                        status = 'accepted' if (result or {}).get('accepted') else 'rejected'
            except Exception as error:
                if self._current(revision):
                    self.failed(revision, error)
                    status = 'rejected'
            self._acknowledge(frame, status if self._current(revision) else 'replaced')

    def close(self, *, wait=False):
        with self._lock:
            self._closed = True
            self._automatic = self._manual = None
        self._pool.shutdown(wait=wait, cancel_futures=True)


def main(arguments):
    import os
    import socket
    import sys
    from time import perf_counter
    from core import logging as journal
    journal.set_emergency_stream(sys.stderr)
    journal.install_exception_hooks('overlay')
    journal.configure({}, lambda item:journal.emergency(item) if not item.get('body') else None)
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtCore import QObject, pyqtSignal, QTimer, QEvent
    from config import load_config
    from overlay import TranslationOverlay
    from i18n import set_language, tr
    from renpylens_sdk.rpc import RpcPeer, send
    from ui_theme import configure_application_display
    from concurrent.futures import Future
    from copy import deepcopy
    from config import DEFAULT_CONFIG
    from socket import IPPROTO_TCP, TCP_NODELAY

    port, token = arguments
    configure_application_display()
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    config = load_config()
    set_language(config.get("ui_language","auto"),app)
    from overlay_word_selection import warm_word_selection
    warm_word_selection()
    overlay = TranslationOverlay(config)
    from fonts.native import NativeFonts
    from fonts.file_faces import FaceProcess
    font_process = FaceProcess()
    fonts = NativeFonts(compute=font_process)
    overlay.label.configure_fonts(fonts, config)
    class Bridge(QObject):
        notification = pyqtSignal(str,object)
        request = pyqtSignal(str,object,object)
        completed = pyqtSignal(str,object,object)
        ocr_failed = pyqtSignal(object)
        ocr_frame_receipt = pyqtSignal(object)
        window_completed = pyqtSignal(str,object)
        game_translation_completed = pyqtSignal(object)
    bridge = Bridge(overlay)
    from desktop_runtime.latest_display import LatestDisplay
    latest_display=LatestDisplay()
    pending_settings = {}
    game_context = None
    prepared_typography = []

    def present_caption(params, refresh):
        started = perf_counter()
        queued = params.pop('_overlay_font_wait_started', started)
        received = params.pop('_overlay_received_at', queued)
        sent = params.pop('_overlay_sent_at', received)
        diagnostic = params.get('diagnostic')
        with journal.scope(**(diagnostic or {})):
            try:
                if refresh:
                    applied = overlay.refresh_caption_fonts(params)
                    if not applied:
                        return
                elif overlay._deferred_caption is params and not overlay.caption_sleeping:
                    applied = overlay.render_deferred_caption(params)
                else:
                    applied = overlay.display(params)
            except Exception as error:
                journal.exception('desktop','overlay.display_failed',error,process='overlay')
                raise
        finished = perf_counter()
        overlay.last_display_refresh = refresh
        overlay.last_display_ms = (finished - started) * 1000
        if refresh:
            if overlay.last_display_ms > 100:
                journal.emit('desktop', 'overlay.display_slow', process='overlay', refresh=True,
                             render_ms=round(overlay.last_display_ms, 3))
        elif finished-sent>.1:
            journal.emit('desktop','overlay.display_slow',process='overlay',
                entry_id=(params.get('context') or {}).get('id',''),
                transport_ms=round((received-sent)*1000),queue_ms=round((queued-received)*1000),
                font_wait_ms=round((started-queued)*1000),render_ms=round((finished-started)*1000))
        if diagnostic and not refresh and applied is not False:
            stats = overlay.render_statistics()
            stats.pop('last_first_paint')
            peer.notify('diagnostic', {**diagnostic, **stats, 'event':'translation.subtitle_applied'})

    def refresh_caption_fonts():
        if overlay.caption_sleeping:
            return
        if not captions.replan() and overlay._last_display_payload and not overlay._window_pick_message:
            captions.submit(overlay._last_display_payload, refresh=True, replan=True)

    def warm_caption_fonts(typographies):
        if overlay.caption_sleeping:
            return
        fonts.warm((game_context or {}).get('game_id', ''), typographies,
                   show_original=bool(overlay.config.get('overlay_show_original')))

    def receive(method, params):
        nonlocal game_context, prepared_typography
        if method==latest_display.event:
            updates = latest_display.take_updates(params, sleeping=overlay.caption_sleeping)
            for index, update in enumerate(updates):
                receive('display', update)
                if index < len(updates)-1 and not overlay.caption_sleeping:
                    # Qt normally paints between distinct stream bursts.
                    # Catch up an already buffered prefix before its successor.
                    overlay.label.viewport().repaint()
            return
        if method == "config":
            fields = params.get('_changed_fields')
            if fields is not None:
                params = {key: value for key, value in params.items() if key != '_changed_fields'}
            font_revision = fonts.planner.revision
            source_flags = tuple(overlay.config.get(key) for key in ('overlay_show_original', 'show_character_name'))
            overlay.update_config({**params, **pending_settings})
            font_changed = fonts.planner.revision != font_revision
            if font_changed:
                captions.reset_style()
            if (font_changed or source_flags != tuple(overlay.config.get(key) for key in
                    ('overlay_show_original', 'show_character_name'))):
                refresh_caption_fonts()
            if font_changed:
                warm_caption_fonts([*prepared_typography, {}])
            set_language(params.get("ui_language","auto"),app)
            if ocr.session:
                ocr.update_appearance(fields)
        elif method == "toggle":
            overlay.setVisible(not overlay.isVisible())
        elif method == "hide":
            overlay.hide()
        elif method == "show":
            overlay.show()
        elif method == "reset":
            overlay.reset_to_default_position()
        elif method == "display":
            params['_overlay_font_wait_started'] = perf_counter()
            will_reveal = params.get('rate_limited') and not overlay._rate_limited
            if overlay.caption_sleeping and not will_reveal:
                present_caption(params, False)
            else:
                captions.submit(params)
        elif method == "reset_content":
            captions.clear()
            prepared_typography = []
            if fonts.planner is not None: fonts.planner.invalidate()
            overlay.reset_content()
        elif method == 'fonts.invalidate':
            if fonts.planner is not None: fonts.planner.invalidate()
            # Resource arrivals affect pending and future captions. The
            # current frame already has the fonts selected at its first paint.
            captions.replan()
            warm_caption_fonts([*prepared_typography, {}])
        elif method == 'fonts.prepare':
            if params['game_id'] == (game_context or {}).get('game_id'):
                prepared_typography = params['typographies']
                warm_caption_fonts(prepared_typography)
        elif method == "game":
            game_context = params
            if captions.bind_session(game_context):
                if fonts.planner is not None: fonts.planner.invalidate()
                prepared_typography = []
                warm_caption_fonts([{}])
            overlay.set_game_context(params['executable'], params.get('pid', 0))
            overlay.set_game_connected(params.get('connected', False))
        elif method == 'presentation':
            overlay.set_presentation_state(params)
        elif method == 'translation.game_submission':
            overlay.set_game_translation_state(params)
        elif method == 'daily_quota':
            overlay.set_daily_quota(params)
        elif method == 'capabilities':
            overlay.set_capability_state(params)
        elif method == 'ocr.start':
            ocr.start(params)
        elif method == 'ocr.stop':
            ocr.stop()
        elif method == 'ocr.configure':
            ocr.configure(params)
        elif method == 'ocr.control':
            ocr.control(params)
        elif method == 'ocr.result':
            if ocr.result(params):
                peer.notify('diagnostic', {'event':'ocr.result_applied','frame_id':params['frame_id'],
                    'blocks':len(params['blocks']),
                    'translated':sum(bool(block.get('translation')) for block in params['blocks'])})
        elif method == 'ocr.error':
            ocr.error(params)
        elif method == 'ocr.state':
            overlay.ocr_state = params
            overlay._sync_tools()
            ocr.state(params)
    bridge.notification.connect(receive)
    def execute(method, params, result):
        try:
            if method.startswith('fonts.'):
                operation = {'fonts.preview':lambda:fonts.preview(params),
                             'fonts.check':lambda:fonts.check(params)}.get(method)
                if operation is None:
                    raise ValueError('Unknown font command')
                fonts.planner.run(operation,result)
                return
            if method == 'consumer_statistics':
                result.set_result(dict(overlay=overlay.render_statistics(), ocr=ocr.statistics()))
                return
            if method == 'shortcut':
                result.set_result({'handled': overlay.invoke_shortcut(params['action'])})
                return
            if method == "interaction":
                result.set_result(overlay.set_passthrough(params["passthrough"]))
                return
            if method in ("flush", "flush_config"):
                if method == "flush":
                    overlay._autosave_current_edit_if_needed()
                overlay.flush_config()
                flushes.append((result, method == "flush"))
                finish_flushes()
                return
            if method not in {"toggle", "show", "hide"}:
                raise ValueError("Unknown overlay command")
            receive(method, params)
            result.set_result({"visible":overlay.isVisible()})
        except Exception as error:
            journal.exception('desktop','overlay.command_failed',error,process='overlay',operation=method)
            result.set_exception(error)
    bridge.request.connect(execute)
    request_lock = Lock()
    pending_requests = set()
    stopping = False

    def handle(method, params):
        if method == 'fonts.system':
            return fonts.system()
        result = Future()
        with request_lock:
            if stopping:
                raise RuntimeError('Overlay is closing')
            pending_requests.add(result)
            bridge.request.emit(method, params, result)
        try:return result.result(timeout=60 if method.startswith('fonts.') else 30 if method in ("flush", "flush_config") else 5)
        except Exception as error:
            journal.exception('desktop','overlay.command_failed',error,process='overlay',operation=method)
            raise
        finally:
            with request_lock:
                pending_requests.discard(result)
    # Connect Qt receivers before starting the socket reader. Commands queued
    # during startup must reach the GUI thread, including the very first show.
    sock = socket.create_connection(("127.0.0.1",int(port)),timeout=15)
    sock.setsockopt(IPPROTO_TCP,TCP_NODELAY,1)
    send(sock,{"token":token})
    sock.settimeout(None)
    frame_socket = None
    if os.environ.get('RENPYLENS_OVERLAY_FRAME_LANE') == '1':
        frame_socket = socket.create_connection(('127.0.0.1',int(port)), timeout=15)
        send(frame_socket, {'token': token, 'lane': 'ocr-frame'})
        frame_socket.settimeout(None)
    def incoming_event(method, params):
        if method=='display':params={**params,'_overlay_received_at':perf_counter()}
        event=latest_display.offer(method,params)
        if event is not None:bridge.notification.emit(*event)
    peer = RpcPeer(sock,handle,on_event=incoming_event)
    frame_peer = RpcPeer(frame_socket, handle) if frame_socket is not None else peer
    from fonts.async_plans import FontPlans
    from desktop_runtime.caption_fonts import CaptionFontGate
    fonts.planner = FontPlans(fonts, lambda method,params:peer.call(method,params,timeout=45),
                              lambda:captions.plans_changed())
    captions = CaptionFontGate(fonts.planner, overlay.prepare_caption_fonts, present_caption, wait_ms=0)
    fonts.planner.setParent(bridge)
    captions.timer.setParent(bridge)
    def suspend_caption():
        pending = captions.caption
        captions.clear()
        if pending and not pending[1]:
            present_caption(pending[0], False)

    def resume_caption(payload):
        # A manually revealed, retained caption is a repaint. Its original
        # transport timestamps describe the earlier hidden delivery.
        now = perf_counter()
        payload['_overlay_sent_at'] = now
        payload['_overlay_received_at'] = now
        payload['_overlay_font_wait_started'] = now
        captions.submit(payload)
        if captions.caption and captions.caption[0] is payload:
            # Reveal immediately with fonts that remain stable on this page.
            captions.timer.stop()
            captions._show_base()

    overlay.caption_suspended.connect(suspend_caption)
    overlay.resume_caption = resume_caption
    def visibility_changed(visible):
        try:
            peer.notify("visibility",{"visible":visible})
        except OSError:
            pass  # The host may have disconnected while the window is closing.
    overlay.visibility_changed.connect(visibility_changed)
    overlay.interaction_changed.connect(lambda state:peer.notify("interaction",state))
    from collections import deque
    from overlay_view import target_key
    pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix="overlay-request")
    queue = deque()
    active = False
    flushes = []
    config_error = None
    def show_save_error(error):
        recovery = getattr(error,'code','') == 'RECOVERY_REQUIRED'
        overlay.notice.setText(tr('overlay.recovery_required') if recovery else str(error))
        overlay.notice.show()
        # A stopped module must be recovered from the main window. Repeating
        # the same save cannot repair it; keep the pending settings and drafts.
        overlay.retry.setVisible(not recovery)
    def finish_flushes():
        if active or queue:
            return
        while flushes:
            future, include_edit = flushes.pop()
            if (include_edit and overlay._failed) or config_error or overlay._pending_config:
                future.set_exception(RuntimeError(str(config_error or tr("overlay.save_failed"))))
            else:
                future.set_result({"saved":True})
    def start_next():
        nonlocal active
        if active or not queue:
            finish_flushes()
            return
        active = True
        method, params = queue.popleft()
        def request():
            try:
                # Editing targets carry presentation metadata for following
                # dialogue/choices. Only row identity and the edit cross the
                # desktop command boundary; keep the target for completion.
                request_params = ({key:params[key] for key in (
                    'game_id','target_lang','source','translation','expected_version')}
                    if method == 'texts.save' else params)
                if method == 'texts.save' and params.get('id'):
                    request_params['id'] = params['id']
                result = peer.call(method,request_params)
            except Exception as error:
                result = error
            bridge.completed.emit(method,params,result)
        pool.submit(request)
    def submit(method,params):
        nonlocal config_error
        if len(queue) >= 64:
            error = RuntimeError(tr("desktop.queue_busy"))
            if method == 'translation.presentation.set_mode':
                overlay.set_presentation_state({**overlay._presentation, 'switching':False, 'error':'busy'})
            elif method == "texts.save":
                overlay.save_completed(params,error)
            else:
                overlay.notice.setText(str(error)); overlay.notice.show()
                if method == "settings.patch":
                    config_error = error
                    overlay._pending_config.update(params['fields'])
                    show_save_error(error)
            return
        queue.append((method,deepcopy(params)))
        start_next()
    def completed(method,params,result):
        nonlocal active, config_error
        active = False
        if method == "texts.save":
            if not isinstance(result,Exception):
                for name, queued in queue:
                    if name == method and target_key(queued) == target_key(params) and queued['expected_version'] == params['expected_version']:
                        queued['expected_version'] = result['version']
                        draft = overlay._drafts.get(target_key(queued))
                        if draft: draft['expected_version'] = result['version']
            overlay.save_completed(params,result)
            if config_error:
                show_save_error(config_error)
            elif isinstance(result,Exception) and getattr(result,'code','') == 'RECOVERY_REQUIRED':
                show_save_error(result)
        elif method == "settings.patch":
            if 'ocr' in params['fields']:
                ocr.settings_completed(result if isinstance(result,Exception) else None)
            if isinstance(result,Exception):
                config_error = result
                for key,value in params['fields'].items():
                    overlay._pending_config.setdefault(key, pending_settings.get(key, value))
                show_save_error(result)
            else:
                for key,value in params['fields'].items():
                    if pending_settings.get(key) == value: pending_settings.pop(key,None)
                    if overlay._pending_config.get(key) == value: overlay._pending_config.pop(key,None)
                if not pending_settings and not overlay._pending_config:
                    config_error = None
                if not overlay._failed and config_error is None:
                    overlay.notice.hide(); overlay.retry.hide(); overlay.review.hide()
        elif method == 'translation.presentation.set_mode':
            if isinstance(result,Exception):
                overlay.set_presentation_state({**overlay._presentation, 'switching':False,
                                                'error':getattr(result, 'code', 'failed')})
            else:
                overlay.set_presentation_state(result)
        elif isinstance(result,Exception):
            overlay.notice.setText(str(result)); overlay.notice.show()
        start_next()
    bridge.completed.connect(completed)
    def save_configuration(fields):
        pending_settings.update(deepcopy(fields))
        submit("settings.patch",{'fields':fields})
    overlay.config_patch_requested.connect(save_configuration)
    overlay.retry.clicked.connect(overlay.flush_config)
    overlay.edit_saved.connect(lambda value:submit("texts.save",value))
    overlay.autosave_requested.connect(lambda value:submit("texts.save",value))
    overlay.retranslate_requested.connect(lambda:submit("translation.retranslate",{}))
    overlay.show_home_requested.connect(lambda:submit("home.show",{}))
    overlay.show_workbench_requested.connect(lambda:submit("workbench.show",{}))
    overlay.presentation_requested.connect(lambda mode:submit('translation.presentation.set_mode',{'mode':mode}))
    game_controls = ThreadPoolExecutor(max_workers=1,thread_name_prefix='game-translation-control')
    game_translation_error = ''
    def set_game_translation(paused):
        def request():
            try:
                result = peer.call('translation.game_submission.set', {'paused':paused})
            except Exception as error:
                result = error
            bridge.game_translation_completed.emit(result)
        game_controls.submit(request)
    def game_translation_completed(result):
        nonlocal game_translation_error
        if isinstance(result,Exception):
            overlay.set_game_translation_state(None)
            if not overlay._failed and config_error is None:
                game_translation_error = str(result)
                overlay.notice.setText(game_translation_error)
                overlay.notice.show()
        else:
            overlay.set_game_translation_state(result)
            if (game_translation_error and overlay.notice.text() == game_translation_error
                    and not overlay._failed and config_error is None):
                overlay.notice.clear()
                overlay.notice.hide()
            game_translation_error = ''
    bridge.game_translation_completed.connect(game_translation_completed)
    overlay.game_translation_requested.connect(set_game_translation)
    # Window selection waits for a desktop click. Keep it out of the save queue,
    # with a second worker so cancellation can run while the picker is waiting.
    window_pool = ThreadPoolExecutor(max_workers=2,thread_name_prefix='window-attach')
    def window_request(method, params):
        def request():
            try:
                result = peer.call(method,params)
            except Exception as error:
                result = error
            bridge.window_completed.emit(method,result)
        window_pool.submit(request)
    overlay.translation_services_requested.connect(lambda:window_request('translation.services.open',{}))
    def window_completed(method, result):
        if method == 'games.pick_window':
            pid = overlay.window_pick_completed(result)
            if pid:
                window_request('games.attach',{'pid':pid})
        elif method == 'games.attach':
            overlay.window_attach_completed(result)
    bridge.window_completed.connect(window_completed)
    overlay.window_pick_requested.connect(lambda picking:window_request(
        'games.pick_window' if picking else 'games.cancel_window_pick',{}))
    # Capture traffic and long OCR operations must not occupy the edit-save lane.
    from desktop_runtime.ocr_ui import OcrController
    ocr_controls = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ocr-controls')
    frame_sender = OcrFrameSender(lambda params: frame_peer.call('ocr.frame', params, timeout=30),
                                 lambda revision, error: bridge.ocr_failed.emit((revision, error)),
                                 bridge.ocr_frame_receipt.emit)
    last_region = None

    def send_ocr(method, params):
        nonlocal last_region
        if method == 'ocr.frame':
            generation = params.pop('_capture_generation')
            prerequisite = (last_region[1] if last_region and last_region[0] == params['session_id']
                            and not params.get('preview_id') else None)
            frame_sender.offer(params, prerequisite, generation=generation)
            return

        def request():
            try:
                return peer.call(method, params, timeout=30)
            except Exception as error:
                bridge.ocr_failed.emit((None, error))
                return {'accepted': False}

        future = ocr_controls.submit(request)
        if method == 'ocr.region' and params.get('phase') not in ('interaction', 'begin'):
            # A newly selected region must reach the service before its image.
            last_region = params['session_id'], future

    def ocr_failed(failure):
        revision, error = failure
        if revision is None or frame_sender._current(revision):
            ocr.show_error(error)
    bridge.ocr_failed.connect(ocr_failed)
    ocr = OcrController(overlay,send_ocr, pending_frames=frame_sender.pending_frames,
        discard_frames=frame_sender.invalidate,
        pending_settings=lambda:{**pending_settings,**overlay._pending_config})
    bridge.ocr_frame_receipt.connect(ocr.frame_receipt)
    overlay.ocr_requested.connect(lambda params:send_ocr(
        'ocr.control' if 'action' in params else 'ocr.start', params))
    timer = QTimer(bridge)
    timer.timeout.connect(lambda:app.quit() if peer.closed.is_set() or frame_peer.closed.is_set() else None)
    timer.start(250)
    QTimer.singleShot(0,lambda:peer.notify("ready",{"visible":overlay.isVisible()}))
    try:
        return app.exec_()
    finally:
        # A queued GUI command can no longer complete once exec_ returns.
        # Stop admission before disconnecting either socket or its receivers.
        timer.stop()
        captions.clear()
        with request_lock:
            stopping = True
            for future in pending_requests:
                future.cancel()
        peer.close()
        if frame_peer is not peer:
            frame_peer.close()
        peer.reader.join()
        if frame_peer is not peer:
            frame_peer.reader.join()

        # Closing the transports and font process first unblocks producers
        # that could otherwise emit into a destroyed Qt receiver.
        font_process.close()
        fonts.planner.close(wait=True)
        ocr.close()
        ocr_controls.shutdown(wait=True, cancel_futures=True)
        frame_sender.close(wait=True)
        for executor in (window_pool, game_controls, pool):
            executor.shutdown(wait=True, cancel_futures=True)

        # Destroy the widget tree and its signal bridge on the GUI thread,
        # while QApplication and Python callbacks are still fully functional.
        overlay.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        del app
