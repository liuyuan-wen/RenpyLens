"""The only new desktop process which imports Qt."""
def main(arguments):
    import socket
    import sys
    from time import perf_counter
    from core import logging as journal
    journal.set_emergency_stream(sys.stderr)
    journal.install_exception_hooks('overlay')
    journal.configure({}, lambda item:journal.emergency(item) if not item.get('body') else None)
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtCore import QObject, pyqtSignal, QTimer
    from config import load_config
    from overlay import TranslationOverlay
    from i18n import set_language, tr
    from renpylens_sdk.rpc import RpcPeer, send
    from ui_theme import configure_application_display
    from concurrent.futures import Future, ThreadPoolExecutor
    from copy import deepcopy
    from config import DEFAULT_CONFIG

    port, token = arguments
    configure_application_display()
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    config = load_config()
    set_language(config.get("ui_language","auto"),app)
    overlay = TranslationOverlay(config)
    from fonts.native import NativeFonts
    fonts = NativeFonts()
    fonts.configure(config)
    overlay.label.configure_fonts(fonts, config)
    class Bridge(QObject):
        event = pyqtSignal(str,object)
        request = pyqtSignal(str,object,object)
        completed = pyqtSignal(str,object,object)
        ocr_failed = pyqtSignal(object)
        window_completed = pyqtSignal(str,object)
        game_translation_completed = pyqtSignal(object)
    bridge = Bridge()
    from desktop_runtime.latest_display import LatestDisplay
    latest_display=LatestDisplay()
    pending_settings = {}
    game_context = None
    prepared_typography = []

    def present_caption(params, refresh):
        if refresh:
            if overlay.label._edit_range is None and not overlay._window_pick_message:
                overlay.label._compose()
                overlay._adjust_height(caption_update=True)
            return
        started=perf_counter()
        queued=params.pop('_overlay_font_wait_started',started)
        received=params.pop('_overlay_received_at',queued)
        sent=params.pop('_overlay_sent_at',received)
        overlay.label.source_typography = (params.get('context') or {}).get('typography',{})
        overlay.label.font_game_id = (params.get('context') or {}).get('game_id','')
        diagnostic = params.get('diagnostic')
        with journal.scope(**(diagnostic or {})):
            try:overlay.display(params)
            except Exception as error:
                journal.exception('desktop','overlay.display_failed',error,process='overlay')
                raise
        finished=perf_counter()
        if finished-sent>.1:
            journal.emit('desktop','overlay.display_slow',process='overlay',
                entry_id=(params.get('context') or {}).get('id',''),
                transport_ms=round((received-sent)*1000),queue_ms=round((queued-received)*1000),
                font_wait_ms=round((started-queued)*1000),render_ms=round((finished-started)*1000))
        if diagnostic:
            peer.notify('diagnostic', {'event':'translation.subtitle_applied', **diagnostic})

    def refresh_caption_fonts():
        if not captions.replan() and overlay._last_display_payload and not overlay._window_pick_message:
            captions.submit(overlay._last_display_payload, refresh=True)

    def warm_caption_fonts(typographies):
        fonts.warm((game_context or {}).get('game_id', ''), typographies,
                   show_original=bool(overlay.config.get('overlay_show_original')))

    def receive(method, params):
        nonlocal game_context, prepared_typography
        if method==latest_display.event:
            params=latest_display.take(params)
            if params is None:return
            method='display'
        if method == "config":
            font_revision = fonts.planner.revision
            overlay.update_config({**params, **pending_settings})
            if not captions.replan() and fonts.planner.revision != font_revision:
                refresh_caption_fonts()
            if fonts.planner.revision != font_revision:
                warm_caption_fonts([*prepared_typography, {}])
            if ocr.session:
                ocr.configure({'session_id':ocr.session['session_id'],'settings':overlay.config['ocr'],'restart':False})
            set_language(params.get("ui_language","auto"),app)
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
            captions.submit(params)
        elif method == "reset_content":
            captions.clear()
            prepared_typography = []
            if fonts.planner is not None: fonts.planner.invalidate()
            overlay.reset_content()
        elif method == 'fonts.invalidate':
            if fonts.planner is not None: fonts.planner.invalidate()
            refresh_caption_fonts()
            warm_caption_fonts([*prepared_typography, {}])
        elif method == 'fonts.prepare':
            if params['game_id'] == (game_context or {}).get('game_id'):
                prepared_typography = params['typographies']
                warm_caption_fonts(prepared_typography)
        elif method == "game":
            if params != game_context:
                captions.clear()
                if fonts.planner is not None: fonts.planner.invalidate()
                game_context = params
                prepared_typography = []
                warm_caption_fonts([{}])
            overlay.set_game_context(params['executable'], params.get('pid', 0))
        elif method == 'presentation':
            overlay.set_presentation_state(params)
        elif method == 'translation.game_submission':
            overlay.set_game_translation_state(params)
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
    bridge.event.connect(receive)
    def execute(method, params, result):
        try:
            if method.startswith('fonts.'):
                operation = {'fonts.system':lambda:fonts.system(),
                             'fonts.preview':lambda:fonts.preview(params),
                             'fonts.check':lambda:fonts.check(params)}.get(method)
                if operation is None:
                    raise ValueError('Unknown font command')
                if method in ('fonts.preview','fonts.check'):
                    fonts.planner.run(operation,result)
                else:
                    result.set_result(operation())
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
    def handle(method, params):
        result = Future()
        bridge.request.emit(method, params, result)
        try:return result.result(timeout=60 if method.startswith('fonts.') else 30 if method in ("flush", "flush_config") else 5)
        except Exception as error:
            journal.exception('desktop','overlay.command_failed',error,process='overlay',operation=method)
            raise
    # Connect Qt receivers before starting the socket reader. Commands queued
    # during startup must reach the GUI thread, including the very first show.
    sock = socket.create_connection(("127.0.0.1",int(port)),timeout=15)
    send(sock,{"token":token})
    sock.settimeout(None)
    def incoming_event(method, params):
        if method=='display':params={**params,'_overlay_received_at':perf_counter()}
        event=latest_display.offer(method,params)
        if event is not None:bridge.event.emit(*event)
    peer = RpcPeer(sock,handle,on_event=incoming_event)
    from fonts.async_plans import FontPlans
    from desktop_runtime.caption_fonts import CaptionFontGate
    fonts.planner = FontPlans(fonts, lambda method,params:peer.call(method,params,timeout=45),
                              lambda:captions.plans_changed())
    captions = CaptionFontGate(fonts.planner, overlay.prepare_caption_fonts, present_caption)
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
    presentation_error = ''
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
            if method == "texts.save":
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
        nonlocal active, config_error, presentation_error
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
                presentation_error = str(result)
                overlay.notice.setText(presentation_error); overlay.notice.show()
            else:
                if (presentation_error and overlay.notice.text() == presentation_error
                        and not overlay._failed and config_error is None):
                    overlay.notice.clear(); overlay.notice.hide()
                presentation_error = ''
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
            if not overlay._failed and config_error is None and not presentation_error:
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
    ocr_pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ocr-rpc')
    ocr_controls = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ocr-controls')
    def send_ocr(method, params):
        def request():
            try:
                peer.call(method,params)
            except Exception as error:
                bridge.ocr_failed.emit(error)
        # Region gestures and controls must retain their order; frame transport
        # has a separate lane so a screenshot cannot delay Stop.
        (ocr_controls if method in ('ocr.control','ocr.region','main.show') else ocr_pool).submit(request)
    def ocr_failed(error):
        ocr.show_error(error)
    bridge.ocr_failed.connect(ocr_failed)
    ocr = OcrController(overlay,send_ocr,
        pending_settings=lambda:{**pending_settings,**overlay._pending_config})
    overlay.ocr_requested.connect(lambda params:send_ocr(
        'ocr.control' if 'action' in params else 'ocr.start', params))
    timer = QTimer()
    timer.timeout.connect(lambda:app.quit() if peer.closed.is_set() else None)
    timer.start(250)
    QTimer.singleShot(0,lambda:peer.notify("ready",{"visible":overlay.isVisible()}))
    result = app.exec_()
    fonts.planner.close()
    ocr.close()
    peer.close()
    window_pool.shutdown(wait=False,cancel_futures=True)
    game_controls.shutdown(wait=False,cancel_futures=True)
    ocr_pool.shutdown(wait=False,cancel_futures=True)
    ocr_controls.shutdown(wait=False,cancel_futures=True)
    pool.shutdown(wait=False,cancel_futures=True)
    return result
