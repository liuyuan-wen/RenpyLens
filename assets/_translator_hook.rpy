# Hook injected into a Ren'Py game's game/ directory.
# It forwards runtime text to RenpyLens and accepts local control commands.

init python:
    from collections import deque as _tdeque
    import binascii as _tbinascii
    import json as _tjson
    import os as _tos
    import socket as _tsock
    import sys as _tsys
    import threading as _tthread
    from copy import deepcopy as _translator_copy
    import renpy as _translator_runtime
    _translator_kernel_archive = getattr(_translator_runtime, "_renpylens_kernel_path", None) or _tos.environ.get("RENPYLENS_KERNEL_PATH") or _tos.path.join(
        getattr(_translator_runtime.config, "gamedir", ""),
        "_renpylens_semantics.zip",
    )
    if _translator_kernel_archive and _translator_kernel_archive not in _tsys.path:
        _tsys.path.insert(0, _translator_kernel_archive)
    from renpylens_semantics.protocol import EventSequencer as _translator_event_sequencer
    from renpylens_semantics.protocol import PROTOCOL_VERSION as _translator_protocol_version
    from renpylens_semantics.font_coverage import codepoints as _translator_codepoints
    from renpylens_semantics.ui_bindings import exception_active as _translator_exception_active
    from renpylens_semantics.ui_bindings import install_exception_guard as _translator_install_exception_guard
    from renpylens_semantics.renpy_adapter import IdentityIndex as _translator_identity_class
    from renpylens_semantics.renpy_adapter import all_nodes as _translator_all_nodes
    from renpylens_semantics.renpy_adapter import graph_id_for as _translator_graph_id_for
    from renpylens_semantics.story_identity import native_node_id as _translator_native_node_id
    from renpylens_semantics.native_prediction import load_prediction as _translator_load_prediction
    from renpylens_semantics.native_prediction import unavailable_prediction as _translator_unavailable_prediction
    from renpylens_semantics.native_prediction import semantics_source_sha256 as _translator_semantics_fingerprint
    _translator_semantics_sha256 = _translator_semantics_fingerprint(_translator_kernel_archive)
    _translator_kernel_predict, _translator_prediction_status = _translator_load_prediction(_translator_kernel_archive)
    if _translator_kernel_predict is None:
        _translator_kernel_predict = _translator_unavailable_prediction
    from renpylens_semantics.native_embedded import load_embedded as _translator_load_embedded
    from renpylens_semantics.native_embedded import begin_page as _translator_begin_page
    _translator_presentation_class, _translator_embedded_status = _translator_load_embedded(_translator_kernel_archive)

    def _translator_new_session_id():
        # Legacy Ren'Py distributions do not include the uuid module.
        return _tbinascii.hexlify(_tos.urandom(16)).decode("ascii")

    _translator_port = {{SOCKET_PORT}}
    _translator_control_port = {{CONTROL_PORT}}
    _translator_last_menu_signature = None
    _translator_last_current_msg = None
    _translator_reveal_raw = ""
    _translator_last_visible_signature = None
    _translator_redraw_scan = None
    _translator_last_resolved_who = ""
    _translator_scan_running = False
    _translator_scan_cancel_requested = False
    _translator_runtime_ready_sent = False
    _translator_hook_enqueued = _tthread.Event()
    _translator_runtime_enqueued = _tthread.Event()
    _translator_runtime_controls_ready = False
    _translator_startup_load = None
    _translator_presentation_retry = ()
    _translator_lease_id = ''
    _translator_lease_deadline = 0
    _translator_session_id = getattr(
        _translator_runtime, "_renpylens_session_id", None
    ) or _translator_new_session_id()
    _translator_runtime._renpylens_session_id = _translator_session_id
    _translator_state_version = int(getattr(
        _translator_runtime, "_renpylens_state_version", 0
    ) or 0)
    _translator_runtime._renpylens_state_version = _translator_state_version
    _translator_lookahead_limit = 0
    _translator_prefetch_mode = 'advanced'
    _translator_prefetch_generation = None
    _translator_prefetch_count = 10
    _translator_menu_versions = {}
    _translator_original_menu = None
    _translator_was_rollback = False
    _translator_scan_lock = _tthread.Lock()
    _translator_protocol_lock = _tthread.Lock()
    _translator_main_thread_queue = _tdeque()
    _translator_runtime_controls = _tdeque()
    _translator_pending_branch_frame = None
    _translator_control_generation = 0
    _translator_control_ready = _tthread.Event()
    _translator_control_error = ""
    _translator_bound_control_port = None
    _translator_event_counter = _translator_event_sequencer()
    _translator_graph_id = "{{GRAPH_ID}}"
    _translator_pending_game = ''
    _translator_story = None
    _translator_forecast_graph = None
    _translator_watch_paused = False
    if hasattr(_translator_presentation_class, 'bootstrap_story'):
        _translator_pending_game = _tos.environ.get('RENPYLENS_PENDING_STORY', '')
        if not _translator_pending_game:
            _translator_story = _tjson.loads(_tos.environ.get('RENPYLENS_STORY_RUNTIME', 'null'))
        if _translator_story:
            _translator_graph_id = _translator_story['scope'][2]
    _translator_identity = None
    _translator_native_records = {}
    _translator_native_order = _tdeque()
    _translator_native_serial = 0
    _translator_history_rows = {}
    _translator_history_epoch = object()
    _translator_history_ack = None
    _translator_font_workers = _tthread.BoundedSemaphore(2)
    _translator_reading_reporter = None
    _translator_reading_job = 0
    _translator_reading_pending = None
    from renpylens_semantics.game_sdk import ExtensionLoader as _translator_extension_loader
    _translator_extensions = None
    _translator_presentation = None
    _translator_extension_session = _translator_new_session_id()

    def _translator_extension_command(message):
        global _translator_extensions
        if _translator_extensions is None:
            _translator_extensions = _translator_extension_loader(_translator_runtime, _translator_send_type)
        _translator_extensions.handle(message, _translator_session_id)

    def _translator_font_configure(message):
        _translator_runtime._renpylens_fonts_enabled = bool(message.get('enabled'))
        _translator_runtime.exports._renpylens_fonts_enabled = bool(message.get('enabled'))
        refresh = getattr(_translator_presentation, 'reset_font_observations', None)
        if refresh is not None:
            refresh()
        _translator_refresh_typography(_translator_runtime)

    def _translator_refresh_typography(renpy):
        global _translator_last_current_msg
        if _translator_exception_active(renpy):
            return
        if getattr(renpy, '_renpylens_fonts_enabled', False) and _translator_last_current_msg:
            from renpylens_semantics.typography import runtime
            current = dict(_translator_last_current_msg)
            segment = dict(current.get('current_segment') or {})
            if current.get('screen_text'):
                if segment.get('typography'):
                    return
                payload = _translator_get_custom_screen_payload(renpy)
                if payload:
                    if payload.get('displayable') is not None:
                        _translator_capture_screen_typography(renpy, payload)
                    segment = dict(segment or {'source':current.get('what',''),'display_text':current.get('what','')})
                    segment['typography'] = payload.get('typography',{})
                    current['current_segment'] = segment
                    current['choice_segments'] = [dict(source=choice,display_text=choice,typography=font)
                        for choice,font in zip(current.get('choices',()),payload.get('choice_typographies',()))]
            elif segment:
                current['current_segment'] = runtime(renpy,segment,
                    _translator_get_current_node(renpy))
            if (current.get('current_segment') != _translator_last_current_msg.get('current_segment')
                    or current.get('choice_segments') != _translator_last_current_msg.get('choice_segments')):
                current = _translator_remember_current(current)
                _translator_send_type('font_update',**dict((k,current[k]) for k in
                    ('session_id','state_version','node_id','who','what','current_segment','choice_segments') if k in current))

    def _translator_font_resources(message):
        import base64
        import time
        from renpylens_semantics.typography import resources
        session, connection = _translator_session_id, _translator_extension_session
        transfer_id = message.get('transfer_id', '')
        ids = message.get('ids', ())
        clock = getattr(time, 'monotonic', time.time)
        deadline = clock() + 30

        def send(identity, **fields):
            left = deadline - clock()
            if left <= 0 or (session, connection) != (_translator_session_id, _translator_extension_session):
                return False
            packet = dict(fields, type='font_resource', id=identity, session_id=session)
            if transfer_id:
                packet['transfer_id'] = transfer_id
            return _translator_send(packet, timeout=min(1.0, left))

        def transfer():
            if not _translator_font_workers.acquire(False):
                return
            try:
                missing = set(ids)
                for identity, face, data in resources(_translator_runtime, ids):
                    missing.discard(identity)
                    size = len(data)
                    if not size or size > 128 * 1024 * 1024:
                        if not send(identity, error='font-resource-too-large' if size else 'font-resource-unavailable'):
                            return
                        continue
                    for offset in range(0, size, 256 * 1024):
                        if not send(identity, face=face, offset=offset, total=size,
                                    data=base64.b64encode(data[offset:offset + 256 * 1024]).decode('ascii')):
                            return
                for identity in missing:
                    if not send(identity, error='font-resource-unavailable'):
                        return
            finally:
                _translator_font_workers.release()

        _translator_start_thread(transfer)

    def _translator_prepare_identity(renpy):
        global _translator_graph_id
        global _translator_identity
        if _translator_story or _translator_pending_game or _translator_identity is not None:
            return
        try:
            gamedir = getattr(getattr(renpy, "config", None), "gamedir", "")
            if not _translator_graph_id:
                _translator_graph_id = _translator_graph_id_for(gamedir)
            _translator_identity = _translator_identity_class(
                _translator_graph_id, _translator_all_nodes(renpy), gamedir
            )
        except Exception:
            _translator_graph_id = ""
            _translator_identity = None

    def _translator_node_ref(node):
        if _translator_story or _translator_pending_game:
            native = _translator_native_node_id(_translator_runtime, node)
            return {'node_id': native} if native else None
        if _translator_identity is None:
            return None
        try:
            return _translator_identity.ref_for(node)
        except Exception:
            return None

    def _translator_edge_id(source, target, kind, slot=""):
        if _translator_identity is None:
            return ""
        try:
            return _translator_identity.edge_id(source, target, kind, slot)
        except Exception:
            return ""

    def _translator_protocolize(data_dict):
        msg = dict(data_dict or {})
        with _translator_protocol_lock:
            if "event_seq" not in msg:
                msg["event_seq"] = _translator_event_counter.next()
        msg.setdefault("protocol_version", _translator_protocol_version)
        msg.setdefault("graph_id", _translator_graph_id)
        msg.setdefault("session_id", _translator_session_id)
        msg.setdefault("node_id", "")
        if "state_version" not in msg and msg.get("type") in (
                "current", "prefetch", "branch_prefetch", "menu_selected", "route_invalidated"):
            msg["state_version"] = _translator_state_version
        return msg

    def _translator_menu_id(node):
        if node is None:
            return ""
        ref = _translator_node_ref(node)
        # The hook namespace exposes Ren'Py's RevertableDict as dict,
        # but the story reference above is a plain Python mapping.
        if ref is not None and hasattr(ref, 'get'):
            return ref['node_id']
        if ref is not None and getattr(ref, "node_id", ""):
            return ref.node_id
        name = getattr(node, "name", None)
        if name:
            return _translator_debug_value(name)
        filename = _translator_debug_value(getattr(node, "filename", ""))
        line = _translator_debug_value(getattr(node, "linenumber", ""))
        if not filename and not line:
            return ""
        return "%s:%s" % (filename, line)

    def _translator_history_native_id(entry, checkpoint):
        """Keep bounded host-only identities stable when the native ring evicts rows."""
        global _translator_native_serial
        key = id(entry)
        record = _translator_native_records.get(key)
        if record is None:
            _translator_native_serial += 1
            record = (entry, checkpoint + "/" + str(_translator_native_serial))
            _translator_native_records[key] = record
            _translator_native_order.append(key)
            if len(_translator_native_order) > 512:
                _translator_native_records.pop(_translator_native_order.popleft(), None)
        return record[1]

    def _translator_completed_history(renpy, entries):
        # Old or custom history implementations can append the active entry
        # without marking its kind. Match the active say and its checkpoint,
        # not the text alone (a completed visit can repeat the same line).
        active = getattr(renpy, '_renpylens_display_context', None)
        log = getattr(getattr(renpy, 'game', None), 'log', None)
        checkpoint = getattr(getattr(log, 'current', None), 'identifier', None)
        last = entries[-1] if entries else None
        if (last is not None and active and checkpoint is not None and not getattr(last, 'kind', '')
                and getattr(last, 'rollback_identifier', None) == checkpoint
                and _translator_strip_text_tags(getattr(last, 'what', '') or '').strip()
                    == _translator_strip_text_tags(active[1] or '').strip()):
            entries = entries[:-1]
        return [entry for entry in entries if getattr(entry, 'kind', '') != 'current']

    def _translator_history_position(renpy, node):
        """Read native visit/parent identities without changing rollback state."""
        log = getattr(getattr(renpy, "game", None), "log", None)
        current = getattr(log, "current", None)
        identifier = getattr(current, "identifier", None)
        if identifier is None:
            return {}
        checkpoint = _tjson.dumps(identifier, ensure_ascii=False)
        previous = None
        entries = getattr(renpy.store, "_history_list", ())
        for entry in reversed(_translator_completed_history(renpy, entries)):
            parent = getattr(entry, "rollback_identifier", None)
            text = _translator_strip_text_tags(getattr(entry, "what", "") or "").strip()
            if parent is not None and text:
                anchor = _tjson.dumps(parent, ensure_ascii=False)
                previous = {"checkpoint": anchor, "text": text,
                            "native_id": _translator_history_native_id(entry, anchor)}
                break
        return {
            "visit": checkpoint + "/" + _translator_menu_id(node) + "/" + (previous['native_id'] if previous else 'start'),
            "checkpoint": checkpoint,
            "previous": previous,
            "rollback": bool(renpy.exports.in_rollback()),
        }

    def _translator_native_history(renpy):
        """Copy completed native entries on the engine thread; never evaluate old text."""
        from renpylens_semantics.runtime_compat import normalize_speaker_name
        global _translator_history_rows
        store = getattr(renpy, 'store', None)
        history = getattr(store, '_history_list', None)
        route = getattr(store, '_renpylens_choice_context', '')
        choices = getattr(store, '_renpylens_read_choices', ())
        if history is None or not getattr(store, '_history', True) or not getattr(getattr(renpy, 'config', None), 'history_length', 0):
            _translator_history_rows = {}
            return {'aligned': False, 'complete': False, 'choice_context':route,
                    'entries':list(getattr(store, '_renpylens_pending_choices', ()))}
        entries = []
        rows = {}
        by_anchor = {}
        for parent, choice in choices:
            by_anchor.setdefault(parent, []).append(choice)
        for entry in _translator_completed_history(renpy, history[-257:]):
            identity = id(entry)
            fields = (getattr(entry, 'what', ''), getattr(entry, 'who', ''),
                      getattr(entry, 'rollback_identifier', None), getattr(entry, '_renpylens_read', None))
            cached = _translator_history_rows.get(identity)
            if cached is None or cached[0] is not entry or cached[1] != fields:
                what, who, checkpoint, facts = fields
                what = _translator_strip_text_tags(what or '').strip()
                row = None
                if what:
                    checkpoint = _tjson.dumps(checkpoint, ensure_ascii=False) if checkpoint is not None else ''
                    row = {'what': what, 'display_text': what,
                           'who': normalize_speaker_name(_translator_strip_text_tags(who or '')),
                           'entry_type': 'dialogue', 'checkpoint': checkpoint,
                           'native_id': _translator_history_native_id(entry, checkpoint), 'token_values': {}}
                    if facts:
                        row.update(facts)
                cached = (entry, fields, row)
            rows[identity] = cached
            if cached[2] is None:
                continue
            leading = getattr(store, '_renpylens_leading_choices', ())
            if leading:
                # The first menu may precede the first retained line. Bind its
                # selected choices to that line when the engine completes it.
                entry._renpylens_choices_before = leading
                store._renpylens_leading_choices = ()
            entries.extend(getattr(entry, '_renpylens_choices_before', ()))
            entries.append(cached[2])
            anchor = getattr(entry, '_renpylens_choice_anchor', None)
            if anchor:
                entries.extend(by_anchor.get(anchor, ()))
        _translator_history_rows = rows
        if not entries:
            entries.extend(getattr(store, '_renpylens_pending_choices', ()))
        return {'aligned': True, 'choice_context': route,
                'complete': bool(getattr(store, '_renpylens_history_from_start', False))
                and len(entries) < min(256, renpy.config.history_length), 'entries': entries[-256:]}

    def _translator_history_delta(previous, history):
        old, rows = previous['entries'], history['entries']
        if (not old or len(rows) < len(old) or not history['aligned'] or not previous['aligned']
                or history['choice_context'] != previous['choice_context']
                or history.get('clear_epoch') != previous.get('clear_epoch')):
            return None
        for end in range(len(rows) - 1, -1, -1):
            if rows[end] is old[-1]:
                keep = end + 1
                if keep <= len(old) and all(
                        left is right for left, right in zip(old[-keep:], rows[:keep])):
                    return len(old) - keep, rows[keep:]
                break
        return None

    def _translator_reset_history_cursor():
        global _translator_history_epoch, _translator_history_ack
        with _translator_protocol_lock:
            _translator_history_epoch = object()
            _translator_history_ack = None

    def _translator_history_context(renpy):
        history = getattr(getattr(renpy, 'store', None), '_history_list', ()) or ()
        limit = getattr(getattr(renpy, 'config', None), 'history_length', 0) or 0
        return _translator_history_epoch, min(len(history), limit)

    def _translator_next_state_version():
        global _translator_pending_branch_frame
        _translator_pending_branch_frame = None
        global _translator_state_version
        runtime_version = int(getattr(
            _translator_runtime, "_renpylens_state_version", 0
        ) or 0)
        _translator_state_version = max(_translator_state_version, runtime_version) + 1
        _translator_runtime._renpylens_state_version = _translator_state_version
        return _translator_state_version

    def _translator_remember_current(current):
        global _translator_last_current_msg
        current = _translator_copy(current)
        current.setdefault('session_id', _translator_session_id)
        current.setdefault('node_id', '')
        if 'state_version' not in current:
            current['state_version'] = _translator_next_state_version()
        _translator_last_current_msg = _translator_copy(current)
        return current

    def _translator_suspend_error_capture():
        global _translator_last_current_msg, _translator_last_visible_signature
        global _translator_last_menu_signature, _translator_pending_branch_frame
        _translator_last_current_msg = None
        _translator_last_visible_signature = _translator_last_menu_signature = None
        _translator_pending_branch_frame = None
        _translator_next_state_version()

    def _translator_start_thread(target, args=()):
        thread = _tthread.Thread(target=target, args=args)
        try:
            thread.daemon = True
        except Exception:
            try:
                thread.setDaemon(True)
            except Exception:
                pass
        thread.start()

    def _translator_send(data_dict, timeout=1.0, port=None, history_ack=False):
        sock = None
        kind = data_dict.get('type')
        completed = None
        try:
            # Independent loopback connections can arrive out of order. The
            # host closes each ready socket after installing its dispatch barrier.
            if kind == 'hook_ready':
                completed = _translator_hook_enqueued
            elif kind == 'runtime_ready':
                completed = _translator_runtime_enqueued
                _translator_hook_enqueued.wait(.25)
            elif kind in ('current', 'visible_page', 'prefetch', 'branch_prefetch'):
                if _translator_runtime_ready_sent and not _translator_runtime_enqueued.is_set():
                    _translator_runtime_enqueued.wait(.5)
            if (data_dict.get('type') in ('current','visible_page','prefetch','branch_prefetch','font_update','font_observations')
                    and _translator_exception_active(_translator_runtime, scan_screens=False)):
                return False
            data_dict = _translator_protocolize(data_dict)
            if data_dict.get('type') in ('current', 'visible_page') and data_dict.get('render_pack') == 1:
                import time
                data_dict['wire_sent_at'] = time.time()
                # Python 2 Guests on Windows expose the performance counter as clock.
                mono = getattr(time, 'monotonic', None)
                if mono is None and _tsys.platform == 'win32':
                    mono = getattr(time, 'clock', None)
                if mono is not None:
                    data_dict['client_sent_mono_ms'] = int(mono() * 1000)
            sock = _tsock.socket(_tsock.AF_INET, _tsock.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(("127.0.0.1", port or _translator_port))
            if 'wire_sent_at' in data_dict:
                data_dict['wire_connected_at'] = time.time()
            raw = _tjson.dumps(data_dict, ensure_ascii=False)
            sock.sendall(raw.encode("utf-8"))
            if completed is not None:
                sock.shutdown(_tsock.SHUT_WR)
                sock.settimeout(.25)
                sock.recv(1)
            if history_ack:
                sock.shutdown(_tsock.SHUT_WR)
                return sock.recv(1) == b'1'
            return True
        except Exception:
            return False
        finally:
            if completed is not None:
                completed.set()
            if sock is not None:
                sock.close()

    def _translator_send_type(message_type, **payload):
        msg = {"type": message_type}
        msg["game_extensions_session"] = _translator_extension_session
        msg.update(payload)
        msg = _translator_protocolize(msg)
        _translator_start_thread(_translator_send, (msg,))

    _translator_last_capture_error = None

    def _translator_capture_error(stage, error):
        """Report a repeated capture failure once, without game text or paths."""
        global _translator_last_capture_error
        frames = []
        trace = _tsys.exc_info()[2]
        while trace is not None:
            frames.append({'function': trace.tb_frame.f_code.co_name, 'line': trace.tb_lineno})
            trace = trace.tb_next
        code = type(error).__name__
        key = (stage, code, tuple((row['function'], row['line']) for row in frames[-6:]))
        if key != _translator_last_capture_error:
            _translator_last_capture_error = key
            _translator_send_type('capture_failed', stage=stage, error_code=code, frames=frames[-6:])

    def _translator_send_prefetch_and_branches(prefetch, branch_message):
        _translator_send(prefetch)
        if branch_message:
            _translator_send_branch_prefix(branch_message)

    def _translator_send_archive(archive, epoch, native_length):
        global _translator_history_ack
        history = archive.get('native_history')
        if not history or not history.get('aligned'):
            _translator_send(archive)
            return
        seq = archive['event_seq']
        scope = (archive['session_id'], archive['graph_id'])
        full = dict(archive, history_cursor=seq)
        with _translator_protocol_lock:
            confirmed = _translator_history_ack if epoch is _translator_history_epoch else None
        wire = full
        if (confirmed and confirmed[0] == scope and confirmed[1] < seq and confirmed[2] <= native_length
                and not (archive.get('history_position') or {}).get('rollback')):
            delta = _translator_history_delta(confirmed[3], history)
            if delta is not None:
                dropped, rows = delta
                wire = dict(full, history_delta={'base': confirmed[1], 'drop': dropped},
                            native_history=dict(history, entries=rows))
        accepted = _translator_send(wire, history_ack=True)
        if not accepted and wire is not full:
            # The host may have restarted, evicted the base, or missed a
            # packet. Resend this exact page with a self-contained window.
            accepted = _translator_send(full, history_ack=True)
        if accepted:
            with _translator_protocol_lock:
                if (epoch is _translator_history_epoch and (_translator_history_ack is None
                        or _translator_history_ack[1] < seq)):
                    _translator_history_ack = (scope, seq, native_length, history)

    def _translator_send_live_and_archive(visible, archive, epoch=None, native_length=0):
        if visible.get('story_scope'):
            port = (_translator_story or {}).get('visible_port')
            if not _translator_send(visible, timeout=.25, port=port):
                if not port or not _translator_send(visible, timeout=.25):
                    archive.pop('live_page_protocol', None)
        elif not _translator_send(visible, timeout=.1):
            archive.pop('live_page_protocol', None)
        _translator_send_archive(archive, epoch, native_length)

    def _translator_waiting_for_translation():
        import time
        page = getattr(_translator_runtime,'_renpylens_page_progress',None)
        return bool(page and page[1] in ('waiting','partial') and time.time()-page[2]<8)

    _translator_runtime._renpylens_waiting_for_translation = _translator_waiting_for_translation

    def _translator_deliver_current(renpy, node, current):
        global _translator_last_current_msg
        if _translator_exception_active(renpy):
            _translator_suspend_error_capture()
            return
        if (not hasattr(current, 'get') or 'node_id' not in current
                or not isinstance(current.get('state_version'), int)
                or isinstance(current.get('state_version'), bool)
                or current.get('session_id', _translator_session_id) != _translator_session_id):
            _translator_suspend_error_capture()
            _translator_capture_error('current_identity', ValueError('invalid current identity'))
            return
        current = _translator_remember_current(current)
        node_id = current['node_id']
        # Reserve transport order on the engine thread and send a frozen page
        # before lookahead walks the script. Prediction still reads game state
        # exclusively on this thread.
        # The first say callback can precede the first periodic ready callback.
        # Establish its native identity before the host can prepare this page.
        _translator_mark_runtime_ready()
        import time
        progress = getattr(renpy,'_renpylens_page_progress',None)
        if not progress or progress[0] != current['state_version']:
            renpy._renpylens_page_progress = (current['state_version'],'waiting',time.time(),-1)
        history = current.get('native_history',{})
        history_context = _translator_history_context(renpy) if history.get('aligned') else ()
        if current.get('what') and not current.get('menu_active') and getattr(getattr(renpy,'store',None),'_renpylens_pending_choices', ()):
            renpy.store._renpylens_pending_choices = ()
        # The current rollback-log identifier is regenerated on rollback.
        # Completed native checkpoints retain the exact visited prefix.
        from renpylens_semantics.ui_bindings import context_visit, page_visit
        from renpylens_semantics.render_pack import context_key
        visit = page_visit(history)
        render_context = context_visit(history)
        pack_context = context_key(history)
        if _translator_story:
            script_node = (_translator_native_node_id(renpy,node)
                           if type(node).__name__ in ('Say','TranslateSay','Menu') else '')
            current['story_scope'] = list(_translator_story['scope'])
            history['clear_epoch'] = _translator_story.get('clear_epoch', ['', ''])
            current['script_node'] = script_node
        if _translator_presentation is not None and not current.get('screen_text'):
            segment = current.get('current_segment') or {}
            _translator_begin_page(_translator_presentation, current['state_version'], current['node_id'], current.get('what', ''),
                visit, context_visit=render_context,pack_context=pack_context,
                speaker={'source':current.get('who',''),'character_id':current.get('character_id','')},
                story_source=segment.get('source', current.get('what','')),
                script_node=current.get('script_node',''), native_history=history,
                token_values=segment.get('token_values',{}),
                display_affixes=(segment.get('display_prefix', ''), segment.get('display_suffix', '')),
                menu_id=current.get('menu_id',node_id),choice_segments=current.get('choice_segments',()),
                menu_active=bool(current.get('menu_active')),
                menu_location=getattr(node,'name',None) if current.get('menu_active') else None)
            if (current.get('menu_active') and current.get('choice_segments')
                    and _translator_presentation.enabled):
                # Screen construction can lay out choices before begin_page.
                # Rebind those widgets to the active menu before its first draw.
                _translator_presentation.snapshot()
            if (hasattr(_translator_presentation,'page_translation') and
                    (_translator_story or _translator_bound_control_port is None or
                     getattr(_translator_presentation,'pack_version',0) and (
                         _translator_presentation.enabled or _tos.environ.get('RENPYLENS_LIVE_PAGE_PROTOCOL') == '2'))):
                current['render_pack'] = 1
                pack_scope = getattr(_translator_presentation,'pack_scope',())
                if len(pack_scope)>1:
                    current['pack_target_lang'] = pack_scope[1]
                body = _translator_presentation.page_translation
                current['resolved_body'] = body['translation'] if body else ''
                current['resolved_entry'] = body.get('entry_id','') if body else ''
                current['resolved_speaker'] = (body.get('speaker') or {}).get('translation','') if body else ''
                for choice in current.get('choice_segments', ()):
                    if 'choice_index' not in choice:
                        continue
                    binding = dict(menu_id=current.get('menu_id',node_id),choice_index=choice['choice_index'])
                    row = _translator_presentation.cached('choice',binding,choice['source'])
                    if row:
                        choice['resolved_translation'] = row['translation']
                        choice['resolved_entry'] = row.get('entry_id','')
                segment=current.get('current_segment')
                revisioned = (_tos.environ.get('RENPYLENS_VISIBLE_PAGE_REVISION') == '1'
                              and getattr(_translator_presentation,'visible_page_revision',0) == 1)
                has_story = ((segment or {}).get('source') or current.get('what','')).strip() or any(
                    choice.get('source','').strip() for choice in current.get('choice_segments',()))
                live = (_tos.environ.get('RENPYLENS_LIVE_PAGE_PROTOCOL') == '2' and len(pack_scope)>=2
                        and has_story
                        and not (segment or {}).get('screen_text')
                        and (not current.get('menu_active') or
                             getattr(_translator_presentation,'apply_visible_choices',False)))
                if live:
                    current['live_page_protocol'] = 2
                    _translator_last_current_msg['live_page_protocol'] = 2
                    if revisioned:
                        _translator_presentation.revisioned_delivery = True
                        current['display_identity'] = _translator_presentation.display_identity()
                    current['pack_game_id'] = pack_scope[0]
                    current['render_visit'] = visit
                    current['render_context'] = render_context
                    current['pack_context'] = pack_context
                    current = _translator_protocolize(current)
                visible=dict((key,current[key]) for key in ('session_id','state_version','node_id','menu_id',
                    'menu_active','what','who','character_id','resolved_body','resolved_entry','resolved_speaker',
                    'render_pack','pack_target_lang','reveal_source_end')
                    if key in current)
                if segment is not None:
                    visible['current_segment']=dict((key,segment[key]) for key in
                        ('source','display_text','who','character_id','node_id','italic') if key in segment)
                visible['choice_segments']=[dict((key,row[key]) for key in
                    ('source','display_text','choice_index','node_id','resolved_translation','resolved_entry') if key in row)
                    for row in current.get('choice_segments',())]
                # Give the host the new page before rendering it. This small
                # loopback packet need not wait for another Python thread;
                # the following full event still covers a busy listener.
                visible['type']='visible_page'
                visible['game_extensions_session']=_translator_extension_session
                if live:
                    visible.update(live_page_protocol=2, event_seq=current['event_seq'],pack_game_id=pack_scope[0],
                                   current_segment=dict(segment or {}),
                                   choice_segments=[dict(row) for row in current.get('choice_segments',())],
                                   native_history=dict(history,entries=history.get('entries',())[-50:]),
                                   render_visit=visit, render_context=render_context, pack_context=pack_context,
                                   history_position=current.get('history_position',{}))
                    if revisioned:
                        visible['display_identity'] = current['display_identity']
                    if _translator_story:
                        visible.update(story_scope=current['story_scope'], script_node=script_node)
                    _translator_start_thread(_translator_send_live_and_archive,
                                             (visible,dict(current,prefetch_pending=True)) + history_context)
                else:
                    _translator_send(visible,timeout=.03)
        if current.get('live_page_protocol') != 2:
            pending_current = _translator_protocolize(dict(current, prefetch_pending=True))
            if history_context:
                _translator_start_thread(_translator_send_archive, (pending_current,) + history_context)
            else:
                _translator_start_thread(_translator_send, (pending_current,))
        # Optional lookahead must not undo the already reported current page.
        try:
            if _translator_story:
                if _translator_lookahead_limit:
                    refresh = (_translator_refresh_prefetch, ())
                    if refresh not in _translator_main_thread_queue:
                        _translator_main_thread_queue.append(refresh)
            else:
                _translator_send_forecast(renpy,node,current)
        except Exception as error:
            _translator_capture_error('forecast', error)

    def _translator_refresh_prefetch():
        renpy = _translator_runtime
        if _translator_exception_active(renpy):
            return
        current = _translator_last_current_msg
        node = _translator_get_current_node(renpy)
        if (current and node and current.get('session_id') == _translator_session_id
                and current.get('state_version') == _translator_state_version
                and current.get('node_id') == _translator_menu_id(node)):
            _translator_send_forecast(renpy,node,dict(current))

    def _translator_send_forecast(renpy,node,current):
        if _translator_exception_active(renpy):
            return
        global _translator_pending_branch_frame
        _translator_pending_branch_frame = None
        if _translator_prefetch_mode == 'off' or (_translator_story and not _translator_lookahead_limit):
            return
        upcoming, branches, debug, continuations = _translator_predict(
            renpy, node, prefetch_candidates=True)
        prefetch = {
            "type": "prefetch",
            "session_id": current["session_id"],
            "state_version": current["state_version"],
            "node_id": current["node_id"],
            "prefetch": upcoming,
            "prefetch_debug": debug,
        }
        branch_message = None
        if branches or continuations:
            menu_id = branches[0].get("menu_id", "") if branches else debug["menu_id"]
            prefetch["prefetch_menu_id"] = menu_id
            _translator_menu_versions[menu_id] = current["state_version"]
            branch_message = {
                "type": "branch_prefetch",
                "session_id": current["session_id"],
                "state_version": current["state_version"],
                "menu_id": menu_id,
                "node_id": menu_id,
                "linear": upcoming,
                "branches": branches,
            }
        if current.get('live_page_protocol') == 2:
            prefetch['live_page_protocol'] = 2
            if branch_message:
                branch_message['live_page_protocol'] = 2
        if _translator_story:
            prefetch['story_scope'] = list(_translator_story['scope'])
            if branch_message:
                branch_message['story_scope'] = prefetch['story_scope']
        if _translator_prefetch_generation is not None:
            prefetch['prefetch_generation'] = _translator_prefetch_generation
            if branch_message:
                branch_message['prefetch_generation'] = _translator_prefetch_generation
        prefetch = _translator_protocolize(prefetch)
        if branch_message:
            branch_message = _translator_protocolize(branch_message)
        _translator_start_thread(_translator_send_prefetch_and_branches,
            (prefetch, _translator_freeze_branches(branch_message) if branch_message else None))
        if branch_message and continuations:
            _translator_schedule_branch_continuations(
                continuations, current["state_version"], branch_message)

    def _translator_freeze_branches(message):
        # Branch items are append-only between slices. Freeze the record and
        # the visible prefix length; the sender materializes and encodes it.
        branches = [(dict(row), len(row['items'])) for row in message['branches']]
        return dict(message, branches=branches)

    def _translator_send_branch_prefix(message):
        if (message['state_version'] != _translator_state_version
                or message.get('prefetch_generation') != _translator_prefetch_generation
                or ('session_id' in message and message['session_id'] != _translator_session_id)):
            return
        _translator_send(dict(message, branches=[dict(row, items=row['items'][:length])
                                                 for row,length in message['branches']]))

    def _translator_resume_branch_prefetch(task, state_version, branch_message):
        if (_translator_lookahead_limit <= 0
                or branch_message.get('prefetch_generation') != _translator_prefetch_generation):
            return
        if state_version != _translator_state_version:
            return
        branches = branch_message['branches']
        before = len(branches) + sum(len(row['items']) for row in branches)
        needs_more = task()
        if state_version != _translator_state_version:
            return
        if len(branches) + sum(len(row['items']) for row in branches) != before:
            payload = _translator_freeze_branches(branch_message)
            payload.pop("event_seq", None)
            payload = _translator_protocolize(payload)
            _translator_start_thread(_translator_send_branch_prefix, (payload,))
        if needs_more:
            _translator_schedule_branch_continuations([task], state_version, branch_message)

    def _translator_schedule_branch_continuations(tasks, state_version, branch_message):
        global _translator_pending_branch_frame
        for task in tasks:
            args = (task, state_version, branch_message)
            if _translator_drain_main_thread_queue in getattr(_translator_runtime.config, 'periodic_callbacks', ()):
                _translator_pending_branch_frame = args
            else:
                _translator_schedule_on_main_thread(_translator_resume_branch_prefetch, *args)

    def _translator_invalidate_route(reason):
        _translator_reset_history_cursor()
        if _translator_presentation is not None:
            invalidate = _translator_presentation.invalidate_route
            if reason in ('load', 'rollback'):
                invalidate = getattr(_translator_presentation, 'leave_story', invalidate)
            invalidate(clear_history=reason in ('load','start'))
        if reason in ("load", "start"):
            # Only a native start proves that a short prefix is complete.
            # Let the same rollback store as the history carry this proof.
            if reason == "start":
                _translator_runtime.store._renpylens_history_from_start = True
            _translator_native_records.clear()
            _translator_native_order.clear()
            _translator_history_rows.clear()
        global _translator_menu_versions
        global _translator_session_id
        global _translator_last_menu_signature
        global _translator_last_current_msg
        global _translator_last_visible_signature
        global _translator_last_resolved_who
        # These used to be reset by the game's store on load/restart. They
        # now live in the runtime module, so clear capture state explicitly.
        _translator_menu_versions = {}
        _translator_last_menu_signature = None
        _translator_last_current_msg = None
        _translator_last_visible_signature = None
        _translator_last_resolved_who = ""
        _translator_session_id = getattr(
            _translator_runtime, "_renpylens_session_id", _translator_session_id
        )
        state_version = _translator_next_state_version()
        _translator_send_type(
            "route_invalidated",
            session_id=_translator_session_id,
            state_version=state_version,
            reason=reason,
        )

    def _translator_drain_runtime_controls():
        if _translator_runtime_controls_ready:
            for _ in range(len(_translator_runtime_controls)):
                command, message = _translator_runtime_controls.popleft()
                if message.get('session_id') != _translator_session_id:
                    continue
                if command == 'story_scope':
                    if message.get('connection_generation') != _translator_extension_session:
                        _translator_story_result(message, 'stale-connection')
                    else:
                        _translator_change_story_scope(message)
                elif message.get('connection_generation', _translator_extension_session) != _translator_extension_session:
                    continue
                elif command == 'story_warm':
                    warm = getattr(_translator_presentation, 'warm_visits', None)
                    if warm and message.get('graph_id') == _translator_graph_id:
                        warm(message)
                elif _translator_presentation is not None or message.get('action') in ('capabilities','page_progress'):
                    _translator_presentation_command(message)
                elif message.get('request_id'):
                    _translator_send_type('presentation_result', request_id=message['request_id'],
                                          error='Presentation renderer is unavailable', mode='overlay')

    def _translator_wake_display():
        # Wake the event loop with the engine's own redraw event. Unlike
        # PERIODIC or a synthetic input this advances no game clock or script.
        interface = getattr(getattr(_translator_runtime, 'game', None), 'interface', None)
        event = getattr(interface, 'redraw_event', None)
        core = getattr(getattr(_translator_runtime, 'display', None), 'core', None)
        pygame = getattr(core, 'pygame', None)
        if event is not None and pygame is not None:
            try:
                pygame.event.post(event)
            except pygame.error:
                # The display can already be closing. Periodic dispatch remains
                # installed for runtimes which do not expose a redraw event.
                pass

    def _translator_drain_main_thread_queue():
        global _translator_lease_deadline
        global _translator_pending_branch_frame
        branch_frame = _translator_pending_branch_frame
        # Continuations queued by this batch run on the next periodic tick.
        for _ in range(len(_translator_main_thread_queue)):
            callback, args = _translator_main_thread_queue.popleft()
            callback(*args)
        _translator_drain_runtime_controls()
        if branch_frame and _translator_pending_branch_frame is branch_frame:
            _translator_pending_branch_frame = None
            _translator_resume_branch_prefetch(*branch_frame)
        if _translator_lease_deadline:
            import time
            if time.time() >= _translator_lease_deadline:
                _translator_lease_deadline = 0
                _translator_presentation.command(dict(action='mode',mode='overlay',request_id='lease-expired'))
                _translator_send_type('presentation_status', actual_mode='embedded' if _translator_presentation.enabled else 'overlay',
                                      reason='lease-expired')
        if _translator_presentation_retry:
            _translator_retry_presentation_ready()

    def _translator_schedule_on_main_thread(callback, *args):
        try:
            import renpy
        except Exception as e:
            return False, str(e)

        exports_module = None
        invoke = getattr(renpy, "invoke_in_main_thread", None)

        if invoke is None:
            try:
                import renpy.exports as exports_module
            except Exception:
                exports_module = None

            if exports_module is not None:
                invoke = getattr(exports_module, "invoke_in_main_thread", None)

        if invoke is not None:
            try:
                invoke(callback, *args)
                return True, None
            except Exception as e:
                return False, str(e)

        try:
            interface = getattr(getattr(renpy, "display", None), "interface", None)
            invoke_queue = getattr(interface, "invoke_queue", None)
            if invoke_queue is not None:
                invoke_queue.append((callback, args, {}))
            elif _translator_drain_main_thread_queue in getattr(renpy.config, "periodic_callbacks", ()):
                _translator_main_thread_queue.append((callback, args))
            else:
                raise AttributeError("main-thread invoke queue is unavailable")
            return True, None
        except Exception as e:
            return False, str(e)

    def _translator_run_sliced(steps, complete=lambda: None, failed=None):
        import time
        clock = getattr(time, 'monotonic', time.time)
        def tick():
            deadline = clock() + 0.004
            try:
                for _ in range(200):
                    next(steps)
                    if clock() >= deadline:
                        break
            except StopIteration:
                complete()
                return
            except Exception as error:
                if failed is not None:
                    failed(error)
                return
            # This queue drains a snapshot on each periodic tick, so a
            # continuation cannot consume the rest of the current frame.
            if _translator_drain_main_thread_queue in getattr(_translator_runtime.config, 'periodic_callbacks', ()):
                _translator_main_thread_queue.append((tick, ()))
            else:
                ok, error = _translator_schedule_on_main_thread(tick)
                if not ok:
                    steps.close()
                    if failed is not None:
                        failed(RuntimeError(str(error)))
        tick()

    def _translator_watch_story(descriptor):
        global _translator_forecast_graph
        from renpylens_semantics.forecast_graph import ForecastGraph
        _translator_forecast_graph = ForecastGraph.bind(_translator_forecast_graph, descriptor)

    def _translator_send_runtime_ready(launch_cache, loaded):
        global _translator_presentation_retry
        global _translator_lease_deadline
        global _translator_runtime_controls_ready
        from renpylens_semantics.character_scan import store_profiles
        _translator_send_type("runtime_ready", prediction_plugin=_translator_prediction_status,
                              character_profiles=store_profiles(_translator_runtime),
                              embedded_plugin=_translator_embedded_status, startup_render_units=loaded,
                              story_version=_translator_story['scope'][2] if _translator_story else '',
                              render_pack=getattr(_translator_presentation,'pack_version',0),
                              live_page_protocol=2 if _tos.environ.get('RENPYLENS_LIVE_PAGE_PROTOCOL')=='2' else 1,
                              startup_render_name=_tos.path.basename(launch_cache))
        _translator_announce_presentation()
        _translator_runtime_controls_ready = True
        if getattr(_translator_presentation,'pack_version',0) and _translator_presentation.enabled:
            import time
            now = time.time()
            _translator_lease_deadline = now + 12
            _translator_presentation_retry = (now + .25, now + .75, now + 2.0, now + 4.0)

    def _translator_bootstrap_render(snapshot):
        if _translator_graph_id and snapshot.get('graph_id') == _translator_graph_id:
            return _translator_presentation.bootstrap(snapshot)
        return 0

    def _translator_read_startup_render(path):
        global _translator_startup_load
        limit = 64 * 1024
        with open(path, 'rb') as stream:
            if _tos.fstat(stream.fileno()).st_size <= limit:
                return _translator_bootstrap_render(_tjson.loads(stream.read().decode('utf-8')))
            if (getattr(_translator_presentation, 'numbered_cache_sync', False)
                    or getattr(_translator_presentation, 'cumulative_cache_sync', False)):
                prefix = b'{"_startup_workset":'
                initial = stream.read(len(prefix))
                # Current worksets contain the complete cached UI. Read that
                # line before rendering even if it exceeds the story budget;
                # unmarked older full packs still decode on the worker below.
                line = initial + stream.readline() if initial == prefix else b''
                if line.startswith(prefix) and line.endswith(b',\n'):
                    workset = _tjson.loads((line[:-2] + b'}').decode('ascii'))['_startup_workset']
                    return _translator_bootstrap_render(workset)

        # Earlier Hooks supplied only the full snapshot, and earlier Guests
        # may require it. Decode on a worker and apply on the engine thread.
        owner = (_translator_extension_session, _translator_graph_id, _translator_presentation)
        token = _translator_startup_load = object()
        def finish(snapshot):
            global _translator_startup_load
            if owner != (_translator_extension_session, _translator_graph_id, _translator_presentation):
                return
            loaded = 0
            if _translator_startup_load is token:
                _translator_startup_load = None
                if snapshot is not None:
                    try:
                        loaded = _translator_bootstrap_render(snapshot)
                        if loaded:
                            _translator_presentation.redraw()
                    except Exception as error:
                        _translator_capture_error('startup_render', error)
            _translator_send_runtime_ready(path, loaded)
        def read():
            snapshot = None
            try:
                with open(path, 'rb') as stream:
                    snapshot = _tjson.loads(stream.read().decode('utf-8'))
            except Exception as error:
                _translator_capture_error('startup_render', error)
            _translator_schedule_on_main_thread(finish, snapshot)
        _translator_start_thread(read)
        return None

    def _translator_mark_runtime_ready():
        global _translator_presentation
        global _translator_runtime_ready_sent
        if _translator_runtime_ready_sent:
            return
        _translator_prepare_identity(_translator_runtime)
        _translator_runtime_ready_sent = True
        if _translator_presentation is None and _translator_presentation_class is not None:
            _translator_presentation = _translator_presentation_class(_translator_runtime,_translator_send_type)
        launch_cache = _tos.environ.pop('RENPYLENS_STARTUP_RENDER', '')
        loaded = 0
        if _translator_story:
            if _translator_presentation is not None:
                _translator_presentation.bootstrap_story(_translator_story)
            if not _translator_watch_paused:
                _translator_watch_story(_translator_story)
        elif not _translator_pending_game and launch_cache and hasattr(_translator_presentation, 'bootstrap'):
            try:
                loaded = _translator_read_startup_render(launch_cache)
                if loaded is None:
                    launch_cache, loaded = '', 0
            except Exception as error:
                _translator_capture_error('startup_render', error)
        _translator_send_runtime_ready(launch_cache, loaded)

    def _translator_announce_hook_ready():
        if _translator_bound_control_port is None:
            return
        _translator_send_type(
            "hook_ready",
            control_port=_translator_bound_control_port,
            runtime_pid=_tos.getpid(), scope_revision=(_translator_story or {}).get('scope_revision'),
            session_id=_translator_session_id,
            branch_prefetch=_translator_prediction_status["available"],
            prefetch_modes=True, prefetch_control=True,
            prediction_plugin=_translator_prediction_status,
            embedded_plugin=_translator_embedded_status,
            story_scope=list(_translator_story['scope']) if _translator_story else [],
            pending_story_game=_translator_pending_game,
            story_visible_port=(_translator_story or {}).get('visible_port'),
            font_transfer_protocol=1,
            game_extensions=1,
            game_dir=getattr(_translator_runtime.config, "gamedir", ""),
        )

    def _translator_announce_presentation():
        if _translator_bound_control_port is None:
            return
        _translator_send_type('presentation_ready', game_dir=getattr(_translator_runtime.config, 'gamedir', ''),
                                  runtime_pid=_tos.getpid(), scope_revision=(_translator_story or {}).get('scope_revision'),
                                  state_version=_translator_state_version,
                                  prepared_pages=_translator_presentation is not None, embedded_plugin=_translator_embedded_status,
                                  can_capture=True, can_write=_translator_presentation is not None, mode_lease=True,
                                  page_feedback=True,
                                  actual_mode='embedded' if getattr(_translator_presentation,'enabled',False) else 'overlay',
                                  control_port=_translator_bound_control_port,
                                  render_cache=1, render_pack=getattr(_translator_presentation,'pack_version',0),
                                  cumulative_cache_sync=bool(getattr(_translator_presentation,'cumulative_cache_sync',False)),
                                  numbered_cache_sync=bool(getattr(_translator_presentation,'numbered_cache_sync',False)),
                                  overlay_cache_sync=bool(getattr(_translator_presentation,'overlay_cache_sync',False)),
                                  independent_fonts=bool(getattr(_translator_presentation,'independent_fonts',False)),
                                  styled_fonts=bool(getattr(_translator_presentation,'styled_fonts',False)),
                                  text_format=int(getattr(_translator_presentation,'text_format_supported',0)),
                                  font_sample=getattr(_translator_presentation,'font_sample',''),
                                  apply_visible_dialogue=bool(getattr(_translator_presentation,'apply_visible_dialogue',False)),
                                  apply_visible_choices=bool(getattr(_translator_presentation,'apply_visible_choices',False)),
                                  visible_page_revision=getattr(_translator_presentation,'visible_page_revision',0)
                                  if _tos.environ.get('RENPYLENS_VISIBLE_PAGE_REVISION')=='1' else 0,
                                  visible_interfaces=1 if getattr(_translator_presentation,'pack_version',0)==1
                                  and _tos.environ.get('RENPYLENS_LIVE_PAGE_PROTOCOL')=='2' else 0)

    def _translator_retry_presentation_ready():
        global _translator_presentation_retry
        import time
        if time.time() >= _translator_presentation_retry[0]:
            _translator_presentation_retry = _translator_presentation_retry[1:]
            _translator_announce_presentation()

    def _translator_presentation_command(message):
        global _translator_presentation_retry, _translator_lease_id, _translator_lease_deadline
        global _translator_presentation, _translator_presentation_class, _translator_embedded_status
        global _translator_startup_load
        action = message.get('action')
        if message.get('graph_id') and message['graph_id'] != _translator_graph_id:
            return
        if action in ('mode', 'clear', 'cache_sync'):
            _translator_startup_load = None
        if action == 'page_progress':
            progress = getattr(_translator_runtime,'_renpylens_page_progress',None)
            if progress and progress[0]==message.get('state_version') and progress[3]<message['display_revision']:
                import time
                _translator_runtime._renpylens_page_progress=(progress[0],message['state'],time.time(),message['display_revision'])
            return
        if action == 'capabilities':
            if _translator_presentation is None:
                _translator_presentation_class, _translator_embedded_status = _translator_load_embedded(_translator_kernel_archive)
                if _translator_presentation_class is not None:
                    _translator_presentation = _translator_presentation_class(_translator_runtime,_translator_send_type)
                    if _translator_story:
                        _translator_presentation.bootstrap_story(_translator_story)
            _translator_announce_presentation()
            return
        if action == 'lease':
            renewed = bool(_translator_presentation.enabled and _translator_lease_id
                           and message.get('lease_id') == _translator_lease_id)
            if renewed:
                import time
                _translator_lease_deadline = time.time() + 12
            _translator_send_type('presentation_result',request_id=message['request_id'],
                                  mode='embedded' if _translator_presentation.enabled else 'overlay',
                                  lease_renewed=renewed, lease_id=message.get('lease_id'))
            return
        if action == 'mode':
            if not _translator_presentation.command(message):
                return
            _translator_presentation_retry = ()
            import time
            _translator_lease_id = message.get('lease_id','') if message.get('mode') == 'embedded' else ''
            _translator_lease_deadline = time.time()+12 if _translator_lease_id else 0
            return
        elif action == 'prepare' and len(message.get('units', ())) == 1:
            # The host can update the current line before it has the next
            # forecast. The presenter has already matched the route at
            # begin_page and discarded it on a mismatch or invalidation.
            tail = getattr(_translator_presentation, 'prepared', ())
            if tail:
                message = dict(message, units=message['units'] + list(tail))
        _translator_presentation.command(message)

    def _translator_story_result(message, outcome):
        _translator_send_type('story_scope_result', scope_revision=message.get('scope_revision'),
                              outcome=outcome, connection_generation=message.get('connection_generation'))

    def _translator_change_story_scope(message):
        global _translator_story
        global _translator_last_current_msg
        global _translator_graph_id, _translator_pending_game, _translator_watch_paused
        global _translator_pending_branch_frame
        if message.get('detach'):
            _translator_watch_paused = True
            _translator_pending_branch_frame = None
            _translator_watch_story(None)
            if _translator_presentation is not None and hasattr(_translator_presentation, 'detach_index'):
                _translator_presentation.detach_index()
            _translator_story_result(message, 'detached')
            return
        if _translator_watch_paused:
            _translator_story_result(message, 'detached')
            return
        first = not _translator_story
        if first:
            if not _translator_pending_game or message['scope'][0] != _translator_pending_game:
                _translator_story_result(message, 'unsupported-scope')
                return
        elif any(message['scope'][i]!=_translator_story['scope'][i] for i in (0,2)):
            _translator_story_result(message, 'unsupported-scope')
            return
        if message.get('scope_revision',0) < (_translator_story or {}).get('scope_revision',0):
            _translator_story_result(message, 'stale-revision')
            return
        if (not first and tuple(message['scope']) == tuple(_translator_story['scope'])
                and message.get('scope_revision') == _translator_story.get('scope_revision')):
            _translator_announce_hook_ready()
            _translator_announce_presentation()
            return
        if _translator_presentation is not None:
            _translator_presentation.bootstrap_story(message, switching=True)
        if 'verified' in message:
            _translator_watch_story(message)
        _translator_reset_history_cursor()
        _translator_story = message
        _translator_graph_id = message['scope'][2]
        _translator_pending_game = ''
        _translator_announce_hook_ready()
        if _translator_presentation is not None:
            _translator_announce_presentation()
        prior = _translator_last_current_msg
        node = _translator_get_current_node(_translator_runtime)
        _translator_pending_branch_frame = None
        if _translator_exception_active(_translator_runtime):
            _translator_suspend_error_capture()
            return
        if prior and prior.get('screen_text'):
            _translator_suspend_error_capture()
            _translator_custom_screen_interact_callback()
        elif (prior and prior.get('session_id') == _translator_session_id
                and prior.get('state_version') == _translator_state_version
                and type(node).__name__ in ('Say','TranslateSay','Menu')
                and prior.get('node_id') == _translator_menu_id(node)):
            current = dict(prior, graph_id=_translator_graph_id, state_version=_translator_next_state_version())
            current['choice_segments'] = [dict(row) for row in prior.get('choice_segments',())]
            for choice in current['choice_segments']:
                choice.pop('resolved_translation', None)
                choice.pop('resolved_entry', None)
            for field in ('resolved_body','resolved_speaker','resolved_entry','event_seq',
                          'live_page_protocol','display_identity','render_pack','pack_target_lang'):
                current.pop(field, None)
            current['native_history'] = _translator_native_history(_translator_runtime)
            current = _translator_remember_current(current)
            _translator_deliver_current(_translator_runtime, node, current)
        elif prior:
            _translator_suspend_error_capture()

    def _translator_reading_snapshot():
        global _translator_reading_job
        global _translator_reading_pending
        from renpylens_semantics.reading import ReadingReporter, catalog_steps
        reporter = ReadingReporter()
        connection = _translator_extension_session
        snapshot_order = _translator_event_counter.next()
        _translator_reading_job = snapshot_order
        pending = set()
        _translator_reading_pending = pending
        rows = []
        def owned():
            return _translator_reading_job == snapshot_order and connection == _translator_extension_session
        def unavailable(error=None):
            global _translator_reading_pending
            if owned():
                _translator_reading_pending = None
                _translator_send_type('reading_unavailable', snapshot_order=snapshot_order)
        try:
            source = catalog_steps(_translator_runtime)
        except Exception:
            source = None
        if source is None:
            unavailable()
            return
        def collect():
            for row in source:
                if not owned():
                    return
                if row is not None:
                    rows.append(row)
                yield None
        def prepared():
            if not owned():
                return
            # Hash and sort only frozen strings on this worker. Engine objects
            # are read solely by collect() on the main thread.
            def finish():
                try:
                    reporter.finish(rows)
                except Exception:
                    _translator_schedule_on_main_thread(unavailable)
                    return
                _translator_schedule_on_main_thread(commit)
            _translator_start_thread(finish)
        def commit():
            global _translator_reading_reporter
            global _translator_reading_pending
            if not owned():
                return
            _translator_reading_reporter = reporter
            _translator_reading_pending = None
            current = reporter.current(_translator_runtime)
            if current is not None:
                pending.add(current)
            observed = [identifier for identifier in pending if identifier in reporter.blocks]
            reporter.sent.update(observed)
            revision = reporter.revision
            def deliver():
                for offset in range(0, len(rows), 200):
                    if not owned():
                        return
                    _translator_send({'type':'reading_catalog', 'revision':revision, 'snapshot_order':snapshot_order,
                                      'game_extensions_session':connection, 'items':rows[offset:offset + 200]})
                if not owned():
                    return
                _translator_send({'type':'reading_complete', 'revision':revision,
                                  'game_extensions_session':connection,'snapshot_order':snapshot_order,'total':len(rows)})
                for identifier in observed:
                    if not owned():
                        return
                    _translator_send({'type':'reading_seen', 'revision':revision,'block_id':identifier,
                                      'game_extensions_session':connection})
            _translator_start_thread(deliver)
        _translator_run_sliced(collect(), prepared, unavailable)

    def _expand_name_vars(text, renpy=None, strip=True, translate=False):
        from renpylens_semantics.evaluation import make_evaluation
        if renpy is None:
            import renpy
        reader = make_evaluation(renpy)
        try:
            return reader.text_value(text, strip=strip, translate=translate)
        except (reader.Stop, ValueError, SyntaxError, LookupError, TypeError, ArithmeticError):
            literal = _translator_strip_text_tags(text)
            return literal.strip() if strip else literal

    def _translator_get_current_node(renpy):
        current = None
        if hasattr(renpy, "game") and hasattr(renpy.game, "context"):
            context = renpy.game.context()
            if hasattr(context, "current"):
                current_name = context.current
                if current_name and hasattr(renpy.game, "script"):
                    current = renpy.game.script.lookup(current_name)
        return current

    def _translator_debug_value(value, limit=160):
        try:
            text = str(value)
        except Exception:
            text = "<unprintable>"
        text = text.replace("\n", " ").replace("\r", " ")
        return text[:limit]

    def _translator_node_debug(node):
        if node is None:
            return {
                "type": "",
                "name": "",
                "filename": "",
                "line": "",
            }
        return {
            "type": node.__class__.__name__,
            "name": _translator_debug_value(getattr(node, "name", "")),
            "filename": _translator_debug_value(getattr(node, "filename", "")),
            "line": _translator_debug_value(getattr(node, "linenumber", "")),
        }

    def _translator_stack_debug(stack):
        try:
            depth = len(stack or [])
        except Exception:
            return {"depth": -1, "top": "<unavailable>"}
        top = ""
        if depth:
            try:
                top = _translator_debug_value(stack[-1])
            except Exception:
                top = "<unavailable>"
        return {"depth": depth, "top": top}

    def _translator_context_debug(renpy):
        result = {
            "current": "",
            "return_stack": {"depth": -1, "top": "<unavailable>"},
            "call_location_stack": {"depth": -1, "top": "<unavailable>"},
        }
        try:
            context = renpy.game.context()
            result["current"] = _translator_debug_value(getattr(context, "current", ""))
            result["return_stack"] = _translator_stack_debug(
                getattr(context, "return_stack", None)
            )
            result["call_location_stack"] = _translator_stack_debug(
                getattr(context, "call_location_stack", None)
            )
        except Exception as e:
            result["error"] = _translator_debug_value(e)
        return result

    def _translator_format_text(renpy, source, resolve):
        from renpylens_semantics.evaluation import _default_format_text
        return _default_format_text(renpy, source, resolve)

    def _translator_strip_text_tags(cleaned):
        import re as _tre
        escaped = "{" + "{"
        def strip_tag(match):
            return escaped if match.group(0) == escaped else ""

        for _ in range(3):
            new_cleaned = _tre.sub(r"\{\{|\{[^{}]*\}", strip_tag, cleaned)
            if new_cleaned == cleaned:
                break
            cleaned = new_cleaned

        cleaned = _tre.sub(
            r"\{\{|\{/?(?:color|alpha|font|size|b|i|u|s|a|cps|w|p|nw|fast|k|rt|rb|space|vspace)\b[^}\n]*\}?",
            strip_tag,
            cleaned,
            flags=_tre.IGNORECASE,
        )
        return cleaned.replace(escaped, "{")

    def _translator_clean_text(renpy, text, strip=True, translate=True):
        if not text:
            return ""
        if "[" not in text and not translate:
            literal = _translator_strip_text_tags(text)
            return literal.strip() if strip else literal
        return _expand_name_vars(text, renpy, strip, translate)

    def _translator_script_segment(renpy, node, displayed=None):
        from renpylens_semantics.graph_machine import render_segment
        if type(node).__name__ not in ("Say", "TranslateSay"):
            text = displayed if displayed is not None else _translator_clean_text(renpy, getattr(node, "what", ""))
            return {"source": text, "display_text": text}
        try:
            segment = render_segment(renpy, node, displayed=displayed)
            if displayed is not None:
                from renpylens_semantics.typography import runtime
                segment = runtime(renpy,segment,node)
            return segment
        except ValueError:
            text = displayed if displayed is not None else _translator_strip_text_tags(getattr(node, "what", "") or "").strip()
            return {"source": text, "display_text": text}

    def _translator_menu_text(renpy, text):
        from renpylens_semantics.graph_machine import render_text
        try:
            return render_text(renpy, text)
        except ValueError:
            return ''

    def _translator_normalize_speaker(value):
        from renpylens_semantics.runtime_compat import normalize_speaker_name
        return normalize_speaker_name(value)

    def _translator_character_id(expression, previous=""):
        """Preserve expressions, but keep literal speakers in the name namespace."""
        if not expression or expression == "narrator":
            return ""
        if expression == "extend":
            return previous
        import ast
        try:
            ast.literal_eval(expression)
        except (ValueError, SyntaxError):
            return expression
        return ""

    def _translator_apply_speaker_state(value, continuation=False):
        global _translator_last_resolved_who

        normalized = _translator_normalize_speaker(value)
        if normalized:
            _translator_last_resolved_who = normalized
            return normalized
        if continuation:
            return _translator_last_resolved_who
        return ""

    def _translator_lookup_name_values(renpy, name):
        results = []
        seen = set()
        try:
            string_types = (basestring,)
        except NameError:
            string_types = (str,)
        if not name or not isinstance(name, string_types):
            return results

        def _add(value):
            if value is None:
                return
            marker = id(value)
            if marker in seen:
                return
            seen.add(marker)
            results.append(value)

        try:
            _add(getattr(renpy.store, name, None))
        except Exception:
            pass
        try:
            if hasattr(renpy, "python") and hasattr(renpy.python, "py_eval"):
                _add(renpy.python.py_eval(name))
        except Exception:
            pass
        try:
            persistent_obj = getattr(renpy.store, "persistent", None)
            if persistent_obj is not None:
                _add(getattr(persistent_obj, name, None))
        except Exception:
            pass
        try:
            if hasattr(renpy, "game") and hasattr(renpy.game, "persistent"):
                _add(getattr(renpy.game.persistent, name, None))
        except Exception:
            pass
        return results

    def _translator_extract_widget_text(renpy, widget, resolved=False):
        if widget is None:
            return ""
        def visible(value):
            from renpylens_semantics.typography import is_symbol_text
            return "" if value and is_symbol_text(renpy,widget,value) else value
        try:
            presenter = globals().get('_translator_presentation')
            try:
                captured = presenter is not None and widget in presenter.source_states
            except (AttributeError, TypeError):
                captured = False
            if captured:
                return visible(presenter.source(widget))
            if getattr(widget, 'tokenized', False):
                from renpylens_semantics.ui_bindings import token_text
                kinds = renpy.text.text
                return visible(token_text(getattr(widget,'tokens',None) or widget.text,kinds.TEXT,kinds.PARAGRAPH))
            try:
                string_types = (basestring,)
            except NameError:
                string_types = (str,)
            text_value = getattr(widget, "text", "")
            parts = []

            def _append_text(value):
                if isinstance(value, string_types):
                    parts.append(value)
                    return
                try:
                    iterator = iter(value)
                except TypeError:
                    return
                for nested_value in iterator:
                    _append_text(nested_value)

            _append_text(text_value)
            if not parts:
                return ""
            text_value = u"".join(parts)
            if resolved:
                import re
                return visible(re.sub(r"\{[^{}]*\}", "", text_value).strip())
            return visible(_translator_clean_text(renpy, text_value))
        except Exception:
            return ""

    def _translator_get_visible_who(renpy):
        # Read Text objects, never pixels or scope metadata. None means unavailable;
        # an empty string means an existing name widget is intentionally empty.
        # The isolated Hook imports the engine package; screen APIs are public
        # exports rather than package attributes in current Ren'Py versions.
        exports = getattr(renpy, "exports", None)
        get_widget = getattr(exports, "get_widget", None) or getattr(renpy, "get_widget", None)
        get_screen = getattr(exports, "get_screen", None) or getattr(renpy, "get_screen", None)
        screens = []
        context = getattr(renpy, "_renpylens_display_context", None)
        if context and context[2]:
            screens.append(context[2])
        try:
            node = _translator_get_current_node(renpy)
            variable = getattr(node, "who", None)
            character = getattr(renpy.store, variable, None) if variable else None
            custom_screen = getattr(character, "screen", None)
            if custom_screen:
                screens.append(custom_screen)
        except Exception:
            pass
        screens.extend(("say", "multiple_say", "nvl"))
        for screen_name in screens:
            try:
                widget = get_widget(screen_name, "who")
                if widget is not None:
                    return _translator_normalize_speaker(
                        _translator_extract_widget_text(renpy, widget, resolved=True))
                screen = get_screen(screen_name)
                widgets = getattr(screen, "widgets", None) or {}
                for widget_id, widget in widgets.items():
                    # Match name labels, not fields such as name_font or filename.
                    if str(widget_id).lower() not in (
                        "speaker", "name", "speaker_name", "character_name", "who_name"):
                        continue
                    if hasattr(widget, "text"):
                        return _translator_normalize_speaker(
                            _translator_extract_widget_text(renpy, widget, resolved=True))
            except Exception:
                pass
        try:
            widget = get_widget(None, "who")
            if widget is not None:
                return _translator_normalize_speaker(
                    _translator_extract_widget_text(renpy, widget, resolved=True))
        except Exception:
            pass
        return None

    def _translator_get_visible_what(renpy):
        # Input interactions may leave the previous say screen visible.
        # Let screen capture report the input prompt instead of stale dialogue.
        exports = getattr(renpy, "exports", None)
        get_mode = getattr(exports, "get_mode", None) or getattr(renpy, "get_mode", None)
        get_screen = getattr(exports, "get_screen", None) or getattr(renpy, "get_screen", None)
        get_widget = getattr(exports, "get_widget", None) or getattr(renpy, "get_widget", None)
        if get_mode is not None and get_mode() == "input":
            return ""
        for screen_name in ("say", "multiple_say", "nvl"):
            try:
                screen_obj = get_screen(screen_name)
                if screen_obj is not None:
                    scope = getattr(screen_obj, "scope", None)
                    if scope and "what" in scope:
                        visible = _translator_strip_text_tags(str(scope.get("what") or "")).strip()
                        if visible:
                            return visible
            except Exception:
                pass

            for widget_id in ("what", "dialogue", "text"):
                try:
                    widget = get_widget(screen_name, widget_id)
                    visible = _translator_extract_widget_text(renpy, widget)
                    if visible:
                        return visible
                except Exception:
                    pass

        try:
            widget = get_widget(None, "what")
            visible = _translator_extract_widget_text(renpy, widget)
            if visible:
                return visible
        except Exception:
            pass

        return ""

    def _translator_collect_displayable_text(renpy, displayable, typography=None):
        from renpylens_semantics.ui_bindings import is_text_widget, display_children as _children
        body = []
        choices = []
        seen_displayables = set()
        seen_body = set()
        seen_choices = set()
        context = getattr(renpy, "context", None)
        in_game_menu = bool(context and getattr(context(), "_menu", False))

        def _remember(node, text):
            if typography is not None and text and text not in typography:
                from renpylens_semantics.typography import capture
                typography[text] = capture(renpy,text,text,widget=node)

        def _button_text(node):
            parts = []
            visited = set()

            def _collect(current, root=False):
                if current is None or id(current) in visited:
                    return
                visited.add(id(current))

                class_name = current.__class__.__name__
                if not root and class_name in (
                    "Button",
                    "ImageButton",
                    "TextButton",
                ):
                    return
                if is_text_widget(renpy,current):
                    clean_text = _translator_extract_widget_text(renpy, current)
                    if clean_text:
                        _remember(current,clean_text)
                        parts.append(clean_text)
                    return
                for child in _children(current):
                    _collect(child)

            _collect(node, root=True)
            value = " ".join(parts)
            if typography is not None and value:
                from renpylens_semantics.typography import combine
                typography[value] = combine(parts,typography,' ')
            return value

        def _button_text_role(node):
            role = "body" if in_game_menu else "choice"
            pending = [
                getattr(node, "action", None),
                getattr(node, "clicked", None),
            ]
            visited = set()
            while pending:
                action = pending.pop()
                if action is None or id(action) in visited:
                    continue
                visited.add(id(action))
                class_name = action.__class__.__name__
                # FileAction resolves to FileSave/FileLoad in the engine.
                # Skip the whole slot, including its timestamp/save name.
                if class_name in (
                    "FileSave", "FileLoad", "FileDelete", "FileAction",
                    "FilePage", "FilePageNext", "FilePagePrevious",
                ):
                    return "skip"
                if class_name.startswith("Toggle") or class_name in (
                    "ShowMenu", "MainMenu", "Start", "OpenURL",
                ):
                    role = "body"
                if class_name in ("list", "tuple", "RevertableList"):
                    pending.extend(action)
            return role

        def _button_is_interactive(node):
            # Ren'Py screens commonly use a bare ``button`` as a styled
            # container. It looks like a Button in the display tree but has
            # no input action, so its text is ordinary screen copy rather
            # than a selectable choice.
            for attribute in ("action", "clicked", "alternate"):
                if getattr(node, attribute, None) is not None:
                    return True
            return bool(getattr(node, "keymap", None))

        def _walk(node, inside_button=False):
            if node is None:
                return

            marker = id(node)
            if marker in seen_displayables:
                return
            seen_displayables.add(marker)

            class_name = node.__class__.__name__
            is_button = class_name in (
                "Button",
                "ImageButton",
                "TextButton",
            )

            if is_button:
                interactive = _button_is_interactive(node)
                role = _button_text_role(node) if interactive else "body"
                if role == "skip":
                    return
                clean_text = _button_text(node) if interactive else ""
                if interactive and role == "body":
                    if clean_text and clean_text not in seen_body:
                        seen_body.add(clean_text)
                        body.append(clean_text)
                elif interactive and clean_text and clean_text not in seen_choices:
                    seen_choices.add(clean_text)
                    choices.append(clean_text)
            elif is_text_widget(renpy,node) and not inside_button:
                clean_text = _translator_extract_widget_text(renpy, node)
                if clean_text and clean_text not in seen_body:
                    _remember(node,clean_text)
                    seen_body.add(clean_text)
                    body.append(clean_text)

            for child in _children(node):
                _walk(
                    child,
                    inside_button or (is_button and _button_is_interactive(node)),
                )

        _walk(displayable)
        return body, choices

    def _translator_is_menu_page(renpy):
        store = getattr(renpy, "store", None)
        if getattr(store, "main_menu", False) or getattr(store, "_menu", False):
            return True
        try:
            context = renpy.game.context()
            if getattr(context, "_menu", False):
                return True
            layers = context.scene_lists.layers
        except Exception:
            return False

        # A custom menu may be opened with Show/CallScreen instead of
        # ShowMenu. Its menu tag still identifies it, on any screen layer.
        for entries in layers.values():
            for entry in (entries or []):
                tag = getattr(entry, "tag", None)
                if "$" in str(tag or ""):
                    continue
                screen = getattr(entry, "displayable", None)
                if screen is None or screen.__class__.__name__ != "ScreenDisplayable":
                    continue
                if (tag == "menu" or getattr(screen, "tag", None) == "menu"
                        or getattr(getattr(screen, "screen", None), "tag", None) == "menu"):
                    return True
        return False

    def _translator_get_custom_screen_payload(renpy):
        if _translator_exception_active(renpy) or _translator_is_menu_page(renpy):
            return None
        try:
            scene_lists = renpy.game.context().scene_lists
            # Ren'Py stores (layer, tag) in older engines and
            # (layer, tag, displayable) in newer ones.
            transient_screens = set(
                tuple(entry[:2]) for entry in
                (getattr(scene_lists, "additional_transient", None) or [])
            )
            layers = getattr(scene_lists, "layers", None) or {}
        except Exception:
            return None

        candidates = []
        for layer, entries in layers.items():
            for entry in (entries or []):
                screen = getattr(entry, "displayable", None)
                if screen is None:
                    continue

                tag = getattr(entry, "tag", None)
                if "$" in str(tag or ""):
                    continue

                # `show text` puts Text (often wrapped in a Transform) on
                # a scene layer, without creating a ScreenDisplayable.
                if screen.__class__.__name__ != "ScreenDisplayable":
                    body, _choices = _translator_collect_displayable_text(renpy,screen)
                    if body:
                        candidates.append({
                            "screen": "scene:%s:%s" % (layer, tag),
                            "what": "\n".join(body),
                            "choices": [],
                            "zorder": getattr(entry, "zorder", 0),
                            "displayable": screen,
                        })
                    continue

                screen_name = getattr(screen, "screen_name", ()) or ()
                if isinstance(screen_name, str):
                    screen_name = (screen_name,)
                primary_name = str(screen_name[0] if screen_name else "")
                if primary_name == "_renpylens_tools":
                    continue
                if primary_name in ("say", "multiple_say", "nvl"):
                    continue

                is_transient = (layer, tag) in transient_screens
                if not is_transient and not bool(getattr(screen, "modal", False)):
                    continue

                body, choices = _translator_collect_displayable_text(renpy,screen)
                if not body and not choices:
                    continue

                candidates.append(
                    {
                        "screen": primary_name,
                        "what": "\n".join(body),
                        "choices": choices,
                        "zorder": getattr(entry, "zorder", 0),
                        "displayable": screen,
                    }
                )

        if not candidates:
            return None

        # Scene-list order resolves equal zorders; the final item is the
        # screen closest to the player.
        candidates.sort(key=lambda item: item["zorder"])
        return candidates[-1]

    def _translator_capture_screen_typography(renpy, payload):
        from renpylens_semantics.typography import combine
        fonts = {}
        body, choices = _translator_collect_displayable_text(renpy, payload['displayable'], fonts)
        payload['typography'] = combine(body, fonts)
        payload['choice_typographies'] = [fonts.get(choice, {}) for choice in choices]

    def _translator_custom_screen_interact_callback():
        import renpy

        global _translator_last_current_msg
        global _translator_last_visible_signature

        try:
            if _translator_is_menu_page(renpy):
                return False

            if _translator_get_visible_what(renpy):
                return False

            cur = _translator_get_current_node(renpy)
            if cur and cur.__class__.__name__ == "Menu":
                return False

            payload = _translator_get_custom_screen_payload(renpy)
            if not payload:
                _translator_last_visible_signature = None
                return False

            what = payload.get("what", "")
            choices = payload.get("choices", [])
            signature = (payload.get("screen", ""), what, tuple(choices))
            if signature == _translator_last_visible_signature:
                return False

            if getattr(renpy, '_renpylens_fonts_enabled', False) and payload.get('displayable') is not None:
                _translator_capture_screen_typography(renpy, payload)
            _translator_last_visible_signature = signature
            # No say widget is visible: this custom interaction supersedes
            # the last story page, even though it has no new dialogue node.
            # Finish deferred paint receipts as stale before publishing UI;
            # otherwise an old accepted body can time out while input is open.
            presenter = globals().get('_translator_presentation')
            if presenter is not None:
                presenter.invalidate_route()
                presenter.snapshot()
            # Keep the callback independently loadable for older injected
            # hooks and small unit-test harnesses that do not provide the
            # optional canonical menu segment helper.
            choice_segments_builder = globals().get(
                "_translator_menu_choice_segments")
            choice_segments = (choice_segments_builder(renpy, cur, choices)
                               if callable(choice_segments_builder) else [])
            msg = {
                "type": "current",
                "who": "",
                "what": what,
                "italic": False,
                "choices": choices,
                "menu_active": bool(choices),
                "screen_text": True,
            }
            if payload.get('typography'):
                msg['current_segment'] = {'source':what,'display_text':what,'typography':payload['typography']}
                msg['choice_segments'] = [dict(source=choice,display_text=choice,typography=font)
                    for choice,font in zip(choices,payload.get('choice_typographies',()))]
            if payload.get("screen", "").startswith("scene:") and cur is not None:
                upcoming, _branches, debug, _continuations = _translator_predict(renpy, cur)
                msg["prefetch"] = upcoming
                msg["prefetch_debug"] = debug
            msg = _translator_remember_current(msg)
            # Story activation resamples a still-visible custom screen. Sending
            # it earlier would publish a menu with no usable graph identity.
            if not _translator_pending_game:
                _translator_start_thread(_translator_send, (msg,))
        except Exception:
            pass
        return False

    def _translator_narrated_menu(renpy, node):
        return (type(node).__name__ == 'Menu' and getattr(node, 'has_caption', False)
                and getattr(renpy.config, 'narrator_menu', False))

    def _translator_install_display_capture(renpy):
        original = renpy.character.display_say
        if getattr(original, "_renpylens_wrapper", False):
            return

        def display_say(who, what, *args, **kwargs):
            # A game can replace config.all_character_callbacks after this
            # hook initializes. Restore our callback at the last possible
            # point before Ren'Py snapshots that list for this dialogue.
            callbacks = renpy.config.all_character_callbacks
            if _translator_callback not in callbacks:
                callbacks.append(_translator_callback)
            previous = getattr(renpy, "_renpylens_display_context", None)
            show = args[0] if args else kwargs.get("show_function")
            character = getattr(show, "__self__", getattr(show, "im_self", None))
            renpy._renpylens_display_context = (who, what, getattr(character, "screen", None))
            interact = args[1] if len(args) > 1 else kwargs.get("interact", True)
            remember = getattr(globals().get('_translator_presentation'), "remember_noninteractive_say", None)
            if (not interact and remember is not None and show is not None
                    and not _translator_narrated_menu(renpy, _translator_get_current_node(renpy))):
                def show_retained(*show_args, **show_kwargs):
                    display = show(*show_args, **show_kwargs)
                    if isinstance(display, tuple) and len(display) == 3:
                        remember(*display)
                    elif isinstance(display, renpy.text.text.Text):
                        # Legacy display_say returns the body directly.
                        remember(display)
                    return display
                if args:
                    args = (show_retained,) + args[1:]
                else:
                    kwargs["show_function"] = show_retained
            try:
                return original(who, what, *args, **kwargs)
            finally:
                renpy._renpylens_display_context = previous

        display_say._renpylens_wrapper = True
        renpy.character.display_say = display_say

    def _translator_resolve_who(renpy, who_value, cur_node=None, callback=False):
        try:
            string_types = (basestring,)
        except NameError:
            string_types = (str,)

        def substitute(value):
            if not isinstance(value, string_types):
                return ""
            # Failure is not a display name. Do not return the source expression.
            formatter = getattr(renpy, "substitute", None)
            if formatter is None:
                formatter = renpy.exports.substitute
            return formatter(value)

        def display_name(value):
            try:
                if isinstance(value, type):
                    return ""
                if hasattr(value, "name"):
                    character = value
                    value = character.name
                    if getattr(character, "dynamic", False):
                        value = value() if callable(value) else renpy.python.py_eval(value)
                    if value is None:
                        return ""
                    prefix = getattr(character, "who_prefix", "")
                    suffix = getattr(character, "who_suffix", "")
                    formatter = getattr(character, "prefix_suffix", None)
                    if formatter is not None:
                        value = formatter("who", prefix, value, suffix)
                    else:
                        value = substitute(prefix) + substitute(value) + substitute(suffix)
                elif callback:
                    # The engine's callback value has already passed prefix_suffix.
                    pass
                else:
                    value = substitute(value)
                import re
                if not isinstance(value, string_types):
                    return ""
                return _translator_normalize_speaker(re.sub(r"\{[^{}]*\}", "", value))
            except Exception:
                return ""

        if callback:
            return display_name(who_value)
        node_who = getattr(cur_node, "who", None)
        if who_value is not None and who_value != node_who:
            resolved = display_name(who_value)
            if resolved:
                return resolved
        expression = node_who if node_who else who_value
        if not isinstance(expression, string_types):
            return display_name(expression)
        for value in _translator_lookup_name_values(renpy, expression):
            resolved = display_name(value)
            if resolved:
                return resolved
        return ""

    def _translator_menu_item_is_visible(renpy, item):
        if not item or len(item) < 2:
            return True

        condition = item[1]
        if condition is None or condition is True:
            return True
        if condition is False:
            return False
        from renpylens_semantics.evaluation import make_evaluation
        reader = make_evaluation(renpy)
        try:
            return bool(reader.evaluate(condition))
        except (reader.Stop, ValueError, SyntaxError, LookupError, TypeError, ArithmeticError):
            return False

    def _translator_predict(renpy, current, limit=None, branch_limit=None, max_steps=1500, time_budget=0.05, choice_selector=None, input_provider=None, screen_selector=None, random_provider=None, stop_selector=None, state_names=None, label_observer=None, prefetch_candidates=False):
        global _translator_prefetch_mode, _translator_prediction_status
        _translator_prepare_identity(renpy)
        implementation = _translator_kernel_predict
        if _translator_prefetch_mode == 'basic':
            from renpylens_semantics.basic_prefetch.graph_machine import predict
            implementation = predict
            limit = 60 if limit is None else limit
        elif _translator_prefetch_mode == 'off':
            implementation = _translator_unavailable_prediction
        options = dict(limit=limit, branch_limit=branch_limit,
            max_steps=max_steps, time_budget=time_budget,
            choice_selector=choice_selector, input_provider=input_provider,
            screen_selector=screen_selector, random_provider=random_provider,
            stop_selector=stop_selector, state_names=state_names,
            label_observer=label_observer,
            services={
                'node_debug': _translator_node_debug,
                'menu_id': _translator_menu_id,
                'node_ref': _translator_node_ref,
                'script_identity': _translator_native_node_id if _translator_story else None,
                'forecast_graph': _translator_forecast_graph.snapshot if _translator_forecast_graph else {},
                'edge_id': _translator_edge_id,
                'format_text': _translator_format_text,
                'strip_text_tags': _translator_strip_text_tags,
                'character_id': _translator_character_id,
                'lookahead_limit': _translator_lookahead_limit,
                'prefetch_count': _translator_prefetch_count,
                'last_current_msg': _translator_last_current_msg,
                'prefetch_candidates': prefetch_candidates,
            },
        )
        try:
            return implementation(renpy,current,**options)
        except Exception as error:
            if _translator_prefetch_mode != 'advanced':
                raise
            _translator_capture_error('prediction',error)
            _translator_prediction_status = dict(_translator_prediction_status,available=False,reason='guest-operation-failed')
            _translator_prefetch_mode = 'basic'
            _translator_send_type('prefetch_status',prefetch_mode='basic',prefetch_generation=_translator_prefetch_generation,
                                  prediction_plugin=_translator_prediction_status)
            from renpylens_semantics.basic_prefetch.graph_machine import predict
            options['limit'] = 60 if limit is None else limit
            return predict(renpy,current,**options)

    def _translator_extract_menu_entries(renpy, menu_node, caption_only=False):
        caption = ""
        choices = []
        seen = set()
        if not menu_node or menu_node.__class__.__name__ != "Menu" or not hasattr(menu_node, "items"):
            return caption, choices

        for item in (menu_node.items or []):
            if not item or len(item) < 1:
                continue
            branch = item[2] if len(item) >= 3 else None
            if caption_only and branch:
                continue
            if not _translator_menu_item_is_visible(renpy, item):
                continue
            clean_choice = _translator_menu_text(renpy, item[0])
            if not clean_choice:
                continue

            # Ren'Py stores a menu caption as an item without a branch block.
            # It is explanatory text, not a selectable option.
            if not branch:
                if not caption:
                    caption = clean_choice
                continue

            if clean_choice not in seen:
                seen.add(clean_choice)
                choices.append(clean_choice)
        return caption, choices

    def _translator_extract_menu_choices(renpy, menu_node):
        return _translator_extract_menu_entries(renpy, menu_node)[1]

    def _translator_menu_choice_segments(renpy, menu_node, choices):
        """Return stable menu option records while retaining legacy text list."""
        result = []
        wanted = set(choices or [])
        for index, item in enumerate(getattr(menu_node, "items", None) or []):
            if not item or len(item) < 3 or not item[2]:
                continue
            if not _translator_menu_item_is_visible(renpy, item):
                continue
            text = _translator_menu_text(renpy, item[0])
            if not text or text not in wanted:
                continue
            target = item[2][0]
            result.append({
                "source": text,
                "display_text": text,
                "node_id": _translator_menu_id(menu_node),
                "edge_id": _translator_edge_id(menu_node, target, "MENU_CHOICE", index),
                "choice_index": index,
            })
            result[-1]['typography'] = _translator_choice_typography(renpy,item[0],text)
        return result

    def _translator_choice_typography(renpy,raw,source,widget=None):
        from renpylens_semantics.text_markup import capture_ranges
        from renpylens_semantics.typography import capture
        result = capture(renpy,raw,source,widget=widget) if getattr(renpy,'_renpylens_fonts_enabled',False) else {}
        return capture_ranges(raw,source,result)

    def _translator_visible_menu_choice_segments(renpy, menu_node, defer_typography=False):
        """Read rendered choices; screen parameters can hide AST menu items."""
        from renpylens_semantics.ui_bindings import is_text_widget, display_children as _children
        try:
            layers = renpy.game.context().scene_lists.layers
        except Exception:
            return None

        items = getattr(menu_node, "items", None) or []
        location = getattr(menu_node, "name", None)
        result = []
        seen = set()
        ready = [False]

        def _choice_index(action):
            if isinstance(action, (list, tuple)) or type(action).__name__ == "RevertableList":
                for child in action:
                    index = _choice_index(child)
                    if index is not None:
                        return index
                return None
            if type(action).__name__ not in ("ChoiceReturn", "Choice"):
                return None
            if getattr(action, "location", location) != location:
                return None
            index = getattr(action, "value", None)
            if isinstance(index, int) and 0 <= index < len(items) and items[index][2]:
                return index
            return None

        def _button_text(node):
            parts = []
            visited = set()

            def _collect(child):
                if child is None or id(child) in visited:
                    return
                visited.add(id(child))
                if is_text_widget(renpy,child):
                    text = _translator_extract_widget_text(renpy, child, resolved=True)
                    if text:
                        parts.append(text)
                elif type(child).__name__ not in ("Button", "ImageButton", "TextButton"):
                    for descendant in _children(child):
                        _collect(descendant)

            for child in _children(node):
                _collect(child)
            return " ".join(parts)

        def _walk(node):
            if node is None or id(node) in seen:
                return
            seen.add(id(node))
            kind = type(node).__name__
            if kind == "ScreenDisplayable":
                # start_interact runs before the screen's first update.
                screen_module = getattr(getattr(renpy, "display", None), "screen", None)
                if getattr(node, "phase", None) in (
                        getattr(screen_module, "PREDICT", 0),
                        getattr(screen_module, "HIDE", 3),
                        getattr(screen_module, "OLD", 4)):
                    return
                if getattr(node, "child", node) is None:
                    return
                scope = getattr(node, "scope", None) or {}
                for entry in scope.get("items", ()) or ():
                    if _choice_index(getattr(entry, "action", None)) is not None:
                        ready[0] = True
                        break
            if kind in ("Button", "ImageButton", "TextButton"):
                index = _choice_index(getattr(node, "action", None))
                if index is None:
                    index = _choice_index(getattr(node, "clicked", None))
                if index is not None:
                    ready[0] = True
                    item = items[index]
                    displayed = _button_text(node)
                    source = _translator_menu_text(renpy, item[0]) or displayed
                    if source:
                        result.append({
                            "source": source,
                            "display_text": displayed or source,
                            "node_id": _translator_menu_id(menu_node),
                            "edge_id": _translator_edge_id(menu_node, item[2][0], "MENU_CHOICE", index),
                            "choice_index": index,
                        })
                        text_widgets = ([child for child in _children(node) if is_text_widget(renpy,child)]
                                        if getattr(renpy,'_renpylens_fonts_enabled',False) else ())
                        widget = text_widgets[0] if len(text_widgets)==1 else None
                        if defer_typography:
                            result[-1]['_widget'] = widget
                        else:
                            result[-1]['typography'] = _translator_choice_typography(renpy,item[0],source,widget)
                    return
            for child in _children(node):
                _walk(child)

        for entries in layers.values():
            for entry in entries or []:
                _walk(getattr(entry, "displayable", None))
        return result if ready[0] else None

    def _translator_collect_branch_nodes(node, queue):
        next_node = getattr(node, "next", None)
        if next_node:
            queue.append(next_node)

        node_type = node.__class__.__name__
        if node_type == "Menu" and hasattr(node, "items"):
            for item in (node.items or []):
                if len(item) >= 3 and item[2]:
                    try:
                        queue.append(item[2][0])
                    except Exception:
                        pass
        elif node_type == "If" and hasattr(node, "entries"):
            for entry in (node.entries or []):
                if len(entry) >= 2 and entry[1]:
                    try:
                        queue.append(entry[1][0])
                    except Exception:
                        pass

    def _translator_scan_cancel_requested_now():
        with _translator_scan_lock:
            return bool(_translator_scan_cancel_requested)

    def _translator_collect_script_nodes_from_source(source):
        nodes = []
        if source is None:
            return nodes

        try:
            if hasattr(source, "values"):
                iterable = source.values()
            else:
                iterable = source
        except Exception:
            return nodes

        try:
            for node in iterable:
                if node is not None:
                    nodes.append(node)
        except Exception:
            return []
        return nodes

    def _translator_collect_script_nodes(renpy):
        script = getattr(getattr(renpy, "game", None), "script", None)
        if script is None:
            return [], "script"

        for attr_name in ("namemap", "all_stmts"):
            try:
                nodes = _translator_collect_script_nodes_from_source(
                    getattr(script, attr_name, None)
                )
            except Exception:
                nodes = []
            if nodes:
                return nodes, attr_name
        return [], "script map"

    def _translator_wait_for_script_nodes(renpy, timeout_seconds=30.0, poll_interval=0.25):
        import time as _ttime

        deadline = _ttime.time() + float(timeout_seconds)
        last_source_name = "script map"

        while True:
            nodes, source_name = _translator_collect_script_nodes(renpy)
            if nodes:
                return nodes

            last_source_name = source_name or "script map"
            if _translator_scan_cancel_requested_now():
                return None
            if _ttime.time() >= deadline:
                raise RuntimeError(
                    "Ren'Py %s is unavailable after waiting %.1fs."
                    % (last_source_name, float(timeout_seconds))
                )
            _ttime.sleep(float(poll_interval))

    def _translator_flush_scan_batch(job_id, batch):
        if not batch:
            return
        _translator_send({
            "type": "bulk_scan_chunk",
            "job_id": job_id,
            "items": list(batch),
        })
        del batch[:]

    def _translator_scan_all(job_id=""):
        _translator_run_sliced(_translator_scan_steps(job_id))

    def _translator_script_node_steps(renpy):
        script = getattr(getattr(renpy, 'game', None), 'script', None)
        for name in ('namemap', 'all_stmts'):
            source = getattr(script, name, None)
            if source is None:
                continue
            values = getattr(source, 'itervalues', None) or getattr(source, 'values', None)
            found = False
            for node in values() if values is not None else source:
                found = found or node is not None
                yield node
            if found:
                return

    def _translator_scan_steps(job_id=""):
        import renpy

        global _translator_scan_running
        global _translator_scan_cancel_requested

        with _translator_scan_lock:
            if _translator_scan_running:
                _translator_send_type(
                    "bulk_scan_error",
                    job_id=job_id,
                    message="A bulk scan is already running.",
                )
                return
            _translator_scan_running = True
            _translator_scan_cancel_requested = False

        try:
            _translator_send_type("bulk_scan_started", job_id=job_id)
            import time
            deadline = time.time() + 30
            queue = []
            while not queue and not _translator_scan_cancel_requested_now():
                for node in _translator_script_node_steps(renpy):
                    yield None
                    if _translator_scan_cancel_requested_now():
                        break
                    if node is not None:
                        queue.append(node)
                if queue or _translator_scan_cancel_requested_now():
                    break
                if time.time() >= deadline:
                    raise RuntimeError("Ren'Py script map is unavailable after waiting 30s.")
                yield None
            if _translator_scan_cancel_requested_now():
                queue = None
            if queue is None:
                _translator_send_type(
                    "bulk_scan_cancelled",
                    job_id=job_id,
                    total=0,
                )
                return
            visited_nodes = set()
            seen_sources = set()
            batch = []

            while queue:
                yield None
                if _translator_scan_cancel_requested_now():
                    _translator_flush_scan_batch(job_id, batch)
                    _translator_send_type(
                        "bulk_scan_cancelled",
                        job_id=job_id,
                        total=len(seen_sources),
                    )
                    return

                node = queue.pop()
                if node is None:
                    continue

                node_id = id(node)
                if node_id in visited_nodes:
                    continue
                visited_nodes.add(node_id)

                if hasattr(node, "what") and hasattr(node, "who"):
                    segment = _translator_script_segment(renpy, node)
                    clean_what = segment["source"]
                    if clean_what:
                        speaker = ""
                        try:
                            speaker = _translator_resolve_who(
                                renpy,
                                getattr(node, "who", ""),
                                node,
                            )
                        except Exception:
                            speaker = ""
                        identity = 'script/renpy/' + _translator_menu_id(node)
                        seen_sources.add(identity)
                        segment.update(entry_type="dialogue",
                                       speaker=_translator_normalize_speaker(speaker),
                                       character_id=_translator_character_id(getattr(node, "who", None)),
                                       id=identity, location={'node':_translator_menu_id(node)})
                        batch.append(segment)

                if node.__class__.__name__ == "Menu" and hasattr(node, "items"):
                    for choice_index, item in enumerate(node.items or []):
                        if not item or len(item) < 1:
                            continue
                        menu_text = _translator_menu_text(renpy, item[0])
                        if menu_text:
                            identity = 'script/renpy/' + _translator_menu_id(node) + '/choice/' + str(choice_index)
                            seen_sources.add(identity)
                            branch = item[2] if len(item) >= 3 else None
                            batch.append(
                                {
                                    "source": menu_text,
                                    "entry_type": "choice" if branch else "dialogue",
                                    "speaker": "",
                                    "id": identity,
                                    "location": {'node':_translator_menu_id(node), 'choice':choice_index},
                                }
                            )

                if len(batch) >= 200:
                    _translator_flush_scan_batch(job_id, batch)

                _translator_collect_branch_nodes(node, queue)

            _translator_flush_scan_batch(job_id, batch)
            _translator_send_type(
                "bulk_scan_finished",
                job_id=job_id,
                total=len(seen_sources),
            )
        except Exception as e:
            _translator_send_type(
                "bulk_scan_error",
                job_id=job_id,
                message=str(e),
            )
        finally:
            with _translator_scan_lock:
                _translator_scan_running = False
                _translator_scan_cancel_requested = False

    def _translator_apply_prefetch_settings(message):
        global _translator_kernel_predict, _translator_prediction_status
        global _translator_prefetch_mode, _translator_prefetch_generation
        global _translator_lookahead_limit, _translator_prefetch_count
        if message.get('graph_id') and message['graph_id'] != _translator_graph_id:
            return
        generation = message.get('prefetch_generation')
        if generation is not None and _translator_prefetch_generation is not None and generation < _translator_prefetch_generation:
            return
        _translator_lookahead_limit = int(message.get('lookahead_limit', 0))
        _translator_prefetch_count = int(message.get('count', 10))
        _translator_prefetch_mode = message.get('prefetch_mode', 'advanced')
        if not _translator_prefetch_count or not _translator_lookahead_limit:
            _translator_prefetch_mode = 'off'
        _translator_prefetch_generation = generation
        if generation is not None and _translator_prefetch_mode == 'advanced':
            _translator_kernel_predict, _translator_prediction_status = _translator_load_prediction(_translator_kernel_archive)
            if _translator_kernel_predict is None:
                _translator_kernel_predict = _translator_unavailable_prediction
                _translator_prefetch_mode = 'basic'
        if generation is not None and (message.get('prefetch_ack') or message.get('prefetch_mode') == 'advanced'):
            _translator_send_type('prefetch_status', prefetch_mode=_translator_prefetch_mode, prefetch_generation=generation,
                                  prediction_plugin=_translator_prediction_status)
        _translator_refresh_prefetch()

    def _translator_handle_control_client(client):
        global _translator_scan_cancel_requested
        global _translator_lookahead_limit

        try:
            client.settimeout(1.0)
            chunks = []
            while True:
                data = client.recv(4096)
                if not data:
                    break
                chunks.append(data)

            if not chunks:
                return

            message = _tjson.loads(b"".join(chunks).decode("utf-8"))
            command = str(message.get("command", "") or "").strip()
            job_id = str(message.get("job_id", "") or "").strip()

            if command == "scan_all":
                ok, err = _translator_schedule_on_main_thread(_translator_scan_all, job_id)
                if not ok:
                    _translator_send_type(
                        "bulk_scan_error",
                        job_id=job_id,
                        message=str(err or "Failed to schedule bulk scan on the main thread."),
                    )
            elif command == "cancel_scan":
                with _translator_scan_lock:
                    _translator_scan_cancel_requested = True
            elif command == "set_prefetch_count":
                if message.get('session_id') != _translator_session_id:
                    return
                if 'prefetch_mode' in message:
                    _translator_schedule_on_main_thread(_translator_apply_prefetch_settings, message)
                else:
                    _translator_lookahead_limit = int(message.get('lookahead_limit',0))
                    _translator_schedule_on_main_thread(_translator_refresh_prefetch)
            elif command == "reading_snapshot":
                _translator_schedule_on_main_thread(_translator_reading_snapshot)
            elif command == 'story_warm':
                if (message.get('session_id') == _translator_session_id and
                        message.get('graph_id') == _translator_graph_id):
                    reader = getattr(_translator_presentation, 'story_index', None)
                    keys = message.get('keys')
                    if message.get('units'):
                        _translator_runtime_controls.append((command, message))
                        if _translator_runtime_controls_ready:
                            _translator_wake_display()
                    elif reader:
                        reader.prewarm(message['scope'], message['clear_epoch'], keys)
            elif command in ('presentation', 'story_scope') and message.get('session_id') == _translator_session_id:
                # hook_ready identifies the listener, not a built renderer.
                # The main thread drains these commands after runtime setup.
                _translator_runtime_controls.append((command, message))
                if (_translator_runtime_controls_ready and message.get('action') in
                        ('apply','visible_dialogue','visible_choices','cache_sync','font_defaults')):
                    _translator_wake_display()
            elif command == 'font_configure' and message.get('session_id') == _translator_session_id:
                _translator_schedule_on_main_thread(_translator_font_configure,message)
            elif command == 'font_resources' and message.get('session_id') == _translator_session_id:
                _translator_schedule_on_main_thread(_translator_font_resources,message)
            elif command == "game_extension":
                if (message.get("session_id") == _translator_session_id and
                        message.get("game_extensions_session") == _translator_extension_session):
                    ok, err = _translator_schedule_on_main_thread(_translator_extension_command, message)
                    if not ok:
                        _translator_send_type("game_extension_result", request_id=message.get("request_id", ""),
                                              handle=message.get("handle", ""),
                                              error=dict(code="MAIN_THREAD_UNAVAILABLE", message=str(err)))
        except Exception:
            pass
        finally:
            try:
                client.close()
            except Exception:
                pass

    def _translator_control_server():
        global _translator_control_error
        global _translator_bound_control_port
        generation = _translator_control_generation
        server = None
        try:
            server = _tsock.socket(_tsock.AF_INET, _tsock.SOCK_STREAM)
            address_option = getattr(_tsock, 'SO_EXCLUSIVEADDRUSE', _tsock.SO_REUSEADDR)
            server.setsockopt(_tsock.SOL_SOCKET, address_option, 1)
            try:
                server.bind(("127.0.0.1", _translator_control_port))
            except _tsock.error:
                server.bind(("127.0.0.1", 0))
            server.listen(5)
            server.settimeout(0.5)
            _translator_bound_control_port = server.getsockname()[1]
            _translator_control_ready.set()
            _translator_announce_hook_ready()
            while generation == _translator_control_generation:
                try:
                    client, _ = server.accept()
                except _tsock.timeout:
                    continue
                _translator_start_thread(_translator_handle_control_client, (client,))
        except Exception as error:
            _translator_control_error = str(error)
            _translator_control_ready.set()
            _translator_send_type('bridge_error', message='RenpyLens control channel: ' + str(error))
        finally:
            if server is not None:
                try:
                    server.close()
                except Exception:
                    pass

    def _translator_reconnect(port):
        global _translator_hook_enqueued, _translator_runtime_enqueued
        _translator_hook_enqueued = _tthread.Event()
        _translator_runtime_enqueued = _tthread.Event()
        global _translator_reading_reporter, _translator_reading_job, _translator_reading_pending
        global _translator_watch_paused
        _translator_watch_paused = False
        global _translator_port
        global _translator_control_port
        global _translator_control_generation
        global _translator_control_error
        global _translator_bound_control_port
        global _translator_runtime_ready_sent, _translator_runtime_controls_ready
        global _translator_presentation_retry
        global _translator_extension_session
        global _translator_kernel_predict
        global _translator_prediction_status
        global _translator_kernel_archive
        global _translator_prefetch_generation, _translator_lookahead_limit
        _translator_prefetch_generation = None
        _translator_lookahead_limit = 0
        kernel_archive = getattr(_translator_runtime, "_renpylens_kernel_path", None) or _translator_kernel_archive
        if _translator_semantics_fingerprint(kernel_archive) != _translator_semantics_sha256:
            raise RuntimeError("The loaded Semantic Kernel has changed; restart the game")
        _translator_kernel_archive = kernel_archive
        _translator_kernel_predict, _translator_prediction_status = _translator_load_prediction(_translator_kernel_archive)
        if _translator_kernel_predict is None:
            _translator_kernel_predict = _translator_unavailable_prediction
        if _translator_extensions is not None:
            _translator_extensions.close()
        _translator_reset_history_cursor()
        _translator_reading_reporter = _translator_reading_job = _translator_reading_pending = None
        _translator_extension_session = _translator_new_session_id()
        if _translator_presentation is not None and hasattr(_translator_presentation, 'reset_control_order'):
            _translator_presentation.reset_control_order()
        _translator_port = int(port)
        if _translator_control_port != _translator_port + 1 or _translator_control_error:
            _translator_control_generation += 1
            _translator_control_port = _translator_port + 1
            _translator_bound_control_port = None
            _translator_control_error = ""
            _translator_control_ready.clear()
            _translator_start_thread(_translator_control_server)
        if _translator_control_ready.is_set() and not _translator_control_error:
            _translator_announce_hook_ready()
        # Resnapshot an existing dialogue/menu, including when the game has
        # been sitting on the same line throughout the desktop restart.
        global _translator_last_visible_signature
        global _translator_last_menu_signature
        _translator_last_visible_signature = None
        _translator_last_menu_signature = None
        _translator_runtime_ready_sent = False
        _translator_runtime_controls_ready = False
        _translator_presentation_retry = ()

    def _translator_menu_interact_callback():
        import renpy

        global _translator_last_menu_signature
        global _translator_last_current_msg
        global _translator_last_visible_signature
        global _translator_last_capture_error
        try:
            if _translator_exception_active(renpy):
                _translator_suspend_error_capture()
                return False
            if _translator_is_menu_page(renpy):
                return False
            cur = _translator_get_current_node(renpy)
            if cur is None or type(cur).__name__ != "Menu":
                return False
            choice_segments = _translator_visible_menu_choice_segments(renpy, cur, defer_typography=True)
            if choice_segments is None:
                return False
            choices = [item["source"] for item in choice_segments]
            menu_id = _translator_menu_id(cur)
            signature = (menu_id, tuple(
                (item["choice_index"], item["source"], item["display_text"])
                for item in choice_segments))
            if signature == _translator_last_menu_signature:
                return False
            for item in choice_segments:
                item['typography'] = _translator_choice_typography(
                    renpy, cur.items[item['choice_index']][0], item['source'], item.pop('_widget'))
            # Engine/screen filtering already evaluated option conditions.
            if _translator_narrated_menu(renpy, cur):
                caption = _translator_get_visible_what(renpy) or ""
            else:
                caption, _ = _translator_extract_menu_entries(renpy, cur, caption_only=True)
            _translator_last_visible_signature = None
            state_version = _translator_next_state_version()
            _translator_menu_versions[menu_id] = state_version
            current_msg = {
                "type": "current",
                "session_id": _translator_session_id,
                "state_version": state_version,
                "node_id": menu_id,
                "menu_id": menu_id,
                "prefetch_menu_id": menu_id,
                "who": "",
                "what": caption,
                "current_segment": _translator_script_segment(renpy, cur, caption),
                "italic": False,
                "choices": choices,
                "choice_segments": choice_segments,
                "menu_active": True,
            }
            current_msg["history_position"] = _translator_history_position(renpy, cur)
            current_msg["native_history"] = _translator_native_history(renpy)
            current_msg = _translator_remember_current(current_msg)
            _translator_deliver_current(renpy, cur, current_msg)
            _translator_last_menu_signature = signature
            _translator_last_capture_error = None
        except Exception as error:
            _translator_capture_error('menu', error)
        return False

    def _translator_redraw_callback():
        import renpy
        import time
        global _translator_redraw_scan
        redraw = False
        if _translator_runtime_controls and _translator_runtime_controls_ready:
            _translator_drain_runtime_controls()
            # needs_redraw callbacks run after Ren'Py has checked its redraw
            # queue. Consume zero-delay invalidations before this draw decision.
            process = getattr(renpy.display.render, 'process_redraws', None)
            if process:
                redraw = bool(process())
        context = renpy.game.context()
        layers = context.scene_lists.layers
        screens = tuple((id(entry), id(getattr(entry.displayable, 'child', None)))
                        for entries in layers.values() for entry in entries)
        stamp = (id(context), context.current, screens)
        now = time.time()
        if (_translator_redraw_scan is not None and stamp == _translator_redraw_scan[0]
                and now - _translator_redraw_scan[1] < .05):
            return redraw
        _translator_redraw_scan = (stamp, now)
        _translator_menu_interact_callback()
        return _translator_custom_screen_interact_callback() or redraw

    def _translator_interact_callback():
        import renpy

        global _translator_last_menu_signature
        global _translator_last_current_msg
        global _translator_last_visible_signature
        global _translator_redraw_scan
        _translator_redraw_scan = None
        try:
            if _translator_exception_active(renpy):
                _translator_suspend_error_capture()
                return
            _translator_mark_runtime_ready()
            if _translator_is_menu_page(renpy):
                _translator_last_menu_signature = None
                return
            if _translator_reading_pending is not None:
                from renpylens_semantics.reading import current_identifier
                identifier = current_identifier(renpy)
                if identifier is not None:
                    _translator_reading_pending.add(identifier)
            if _translator_reading_reporter is not None:
                reading_block = _translator_reading_reporter.current(renpy)
                if reading_block is not None:
                    _translator_send_type("reading_seen", revision=_translator_reading_reporter.revision,
                                          block_id=reading_block)
            cur = _translator_get_current_node(renpy)
            if cur and cur.__class__.__name__ == "Menu":
                _translator_menu_interact_callback()
            else:
                _translator_last_menu_signature = None
                # A transition can redraw the outgoing say window under a
                # With/Scene node after the character callback has finished.
                # Its pixels do not constitute another dialogue visit.
                if cur is not None and type(cur).__name__ not in ("Say", "TranslateSay"):
                    return

                visible_what = _translator_get_visible_what(renpy)
                if visible_what:
                    node_id = _translator_menu_id(cur) if cur is not None else ""
                    visible_who = _translator_get_visible_who(renpy)
                    captured = _translator_last_current_msg or {}
                    if (visible_who is None and captured.get("node_id") == node_id
                            and captured.get("what") == visible_what and not captured.get("menu_active")):
                        # A say screen may omit the name widget. Keep the
                        # speaker already supplied by the dialogue callback.
                        visible_who = captured.get("who")
                    visible_who = _translator_apply_speaker_state(
                        visible_who,
                        continuation=str(visible_who or "").strip().lower() == "extend",
                    )
                    signature = (visible_who, visible_what)
                    if signature != _translator_last_visible_signature:
                        _translator_last_visible_signature = signature
                        msg = {
                            "type": "current",
                            "session_id": _translator_session_id,
                            "state_version": _translator_next_state_version(),
                            "node_id": node_id,
                            "who": visible_who,
                            "character_id": _translator_character_id(getattr(cur, "who", None)),
                            "what": visible_what,
                            "italic": False,
                            "choices": [],
                            "menu_active": False,
                        }
                        msg["current_segment"] = _translator_script_segment(renpy, cur, visible_what)
                        msg["history_position"] = _translator_history_position(renpy, cur)
                        msg["native_history"] = _translator_native_history(renpy)
                        msg = _translator_remember_current(msg)
                        _translator_deliver_current(renpy, cur, msg)
                    _translator_refresh_typography(renpy)
        except Exception:
            pass

    def _translator_refresh_visible_who(renpy):
        global _translator_last_current_msg
        if _translator_exception_active(renpy) or not _translator_last_current_msg:
            return

        try:
            visible_who = _translator_get_visible_who(renpy)
            if visible_who is None:
                return

            current_who = str(_translator_last_current_msg.get("who", "") or "").strip()
            if current_who == visible_who:
                return

            refreshed = dict(_translator_last_current_msg)
            refreshed["who"] = visible_who
            if "current_segment" in refreshed:
                refreshed["current_segment"] = dict(refreshed["current_segment"], who=visible_who)
            refreshed = _translator_remember_current(refreshed)
            if (refreshed.get('native_history') or {}).get('aligned'):
                wire = _translator_protocolize(refreshed)
                _translator_start_thread(_translator_send_archive, (wire,) + _translator_history_context(renpy))
            else:
                _translator_start_thread(_translator_send, (refreshed,))
        except Exception:
            pass

    def _translator_menu_wrapper(*menu_args, **menu_kwargs):
        """Report the real menu result without changing Ren'Py menu semantics."""
        import renpy
        global _translator_last_menu_signature
        current = _translator_get_current_node(renpy)
        menu_id = _translator_menu_id(current) if type(current).__name__ == "Menu" else ""
        _translator_last_menu_signature = None
        result = _translator_original_menu(*menu_args, **menu_kwargs)
        if menu_id and result is not None:
            from renpylens_semantics.ui_bindings import advance_choice_context
            # Ren'Py store assignments participate in rollback and save/load.
            renpy.store._renpylens_choice_context = advance_choice_context(
                getattr(renpy.store, '_renpylens_choice_context', ''), menu_id, result)
            edge_id = ""
            choice_segment = next((segment for segment in
                (_translator_last_current_msg or {}).get("choice_segments", [])
                if segment.get("choice_index") == result), {})
            choice_text = choice_segment.get("source", "")
            try:
                item = current.items[result]
                if not choice_text and item and item[0]:
                    choice_text = _translator_menu_text(renpy, item[0])
                if item and len(item) >= 3 and item[2]:
                    edge_id = _translator_edge_id(
                        current, item[2][0], "MENU_CHOICE", result
                    )
            except Exception:
                pass
            history_position = _translator_history_position(renpy, current)
            if history_position:
                history_position["visit"] += "/choice/" + str(result)
            if choice_text and _translator_story:
                selected = dict(what=choice_text, display_text=choice_text, entry_type='choice',
                                who='', character_id='', choice_path=[[menu_id,result]])
                from renpylens_semantics.story_identity import contextual_key, story_context, story_key
                prior = _translator_last_current_msg or {}
                key = story_key(_translator_native_node_id(renpy,current), 'choice', choice_text, index=result,
                                values=choice_segment.get('token_values'))
                selected.update(story_key=contextual_key(key,story_context(prior.get('native_history') or {})),
                                story_scope=list(_translator_story['scope']))
                completed = next((e for e in reversed(getattr(renpy.store,'_history_list',()) or ())
                                  if getattr(e,'kind','') != 'current'), None)
                if completed is not None:
                    anchor = getattr(completed,'_renpylens_choice_anchor',None)
                    if not anchor:
                        anchor = _translator_new_session_id()
                        completed._renpylens_choice_anchor = anchor
                    old = getattr(renpy.store,'_renpylens_read_choices',())
                    renpy.store._renpylens_read_choices = (old + ((anchor,selected),))[-50:]
                elif (getattr(renpy.store, '_history', True) and getattr(renpy.config, 'history_length', 0)
                      and getattr(renpy.store, '_history_list', None) is not None):
                    leading = getattr(renpy.store, '_renpylens_leading_choices', ())
                    renpy.store._renpylens_leading_choices = (leading + (selected,))[-50:]
                pending = getattr(renpy.store,'_renpylens_pending_choices',())
                renpy.store._renpylens_pending_choices = (pending + (selected,))[-50:]
            _translator_send_type(
                "menu_selected",
                session_id=_translator_session_id,
                state_version=_translator_menu_versions.get(menu_id, _translator_state_version),
                menu_id=menu_id,
                node_id=menu_id,
                edge_id=edge_id,
                choice_index=result,
                choice=choice_text,
                choice_segment=choice_segment,
                history_position=history_position,
            )
        return result

    def _translator_reveal_offset(raw, end, last=False):
        if last or end is None or end >= len(raw):
            return None
        # Engine bounds index tagged text; wire/alignment bounds index clean
        # Unicode scalars, including escaped braces and excluding leading space.
        clean = _translator_strip_text_tags(raw).strip()
        prefix = _translator_strip_text_tags(raw[:end]).lstrip()
        count = min(sum(1 for _ in _translator_codepoints(prefix)),
                    sum(1 for _ in _translator_codepoints(clean)))
        return count if count < sum(1 for _ in _translator_codepoints(clean)) else None

    def _translator_refresh_reveal(renpy, kwargs):
        current = _translator_last_current_msg
        if not current or not current.get('what') or current.get('screen_text'):
            return
        raw = kwargs.get('what') or _translator_reveal_raw
        if not raw or _translator_strip_text_tags(raw).strip() != current['what']:
            return
        end = kwargs.get('end')
        if 'end' not in kwargs:
            # 6.99/7.x callbacks predate the segment kwargs. show_done runs
            # after the native say widget receives its new start/end bounds.
            get_screen = getattr(renpy.exports,'get_screen',None)
            screen = get_screen('say') if get_screen is not None else None
            widget = getattr(screen,'widgets',{}).get('what')
            if widget is None:
                return
            end = widget.end
        reveal = _translator_reveal_offset(raw,end,kwargs.get('last_segment',False))
        if reveal == current.get('reveal_source_end'):
            return
        current['reveal_source_end'] = reveal
        _translator_send_type('text_reveal',session_id=current['session_id'],
            state_version=current['state_version'],node_id=current.get('node_id',''),
            what=current['what'],reveal_source_end=reveal)

    def _translator_callback(event, interact=True, **kwargs):
        import renpy

        global _translator_last_current_msg
        global _translator_last_visible_signature
        global _translator_was_rollback
        global _translator_reveal_raw

        if _translator_exception_active(renpy):
            _translator_suspend_error_capture()
            return

        if event == "begin":
            display_context = getattr(renpy, "_renpylens_display_context", None)
            # Empty window refreshes have no dialogue. Falling back to the AST
            # would republish the previous visit without its speaker or history.
            if display_context is not None and not display_context[1]:
                return
            try:
                rolling_back = bool(renpy.exports.in_rollback())
            except Exception:
                rolling_back = False
            if rolling_back and not _translator_was_rollback:
                _translator_invalidate_route("rollback")
            _translator_was_rollback = rolling_back
            what = kwargs.get("what", "")
            raw_who = kwargs.get("who", "")
            if display_context is not None:
                raw_who, captured_what = display_context[:2]
                what = captured_what
            if what is None:
                what = ""
            if raw_who is None:
                raw_who = ""
            if not isinstance(what, str):
                what = str(what)

            cur = None
            try:
                cur = _translator_get_current_node(renpy)
            except Exception:
                pass
            # The following menu publishes this narrator widget and its
            # choices together. It does not get a separate say-page binding.
            if not interact and _translator_narrated_menu(renpy, cur):
                return

            if not what:
                try:
                    if cur and hasattr(cur, "what") and cur.what:
                        what = str(cur.what)
                except Exception:
                    pass

            # At begin, the visible widget can still belong to the previous line.
            who = _translator_resolve_who(renpy, raw_who, cur,
                                          callback=display_context is not None or "who" in kwargs)
            continuation = getattr(cur, "who", None) == "extend"
            who = _translator_apply_speaker_state(who, continuation=continuation)
            character_id = _translator_character_id(
                getattr(cur, "who", None),
                (_translator_last_current_msg or {}).get("character_id", ""))

            is_italic = False
            stripped_what = what.strip()
            if stripped_what.startswith("{i}") and stripped_what.endswith("{/i}"):
                is_italic = True

            # display_say already substituted the script and character affixes.
            # Parsing it again would expand escaped literal brackets twice.
            clean_what = (_translator_strip_text_tags(what).strip()
                          if display_context is not None else
                          _translator_clean_text(renpy, what, translate=False))

            choices = []
            seen_choices = set()
            menu_caption = ""

            def _collect_menu_choices(menu_node):
                global_caption, menu_choices = _translator_extract_menu_entries(renpy, menu_node)
                for clean_choice in menu_choices:
                    if clean_choice not in seen_choices:
                        seen_choices.add(clean_choice)
                        choices.append(clean_choice)
                return global_caption

            menu_caption = _collect_menu_choices(cur)
            if cur and hasattr(cur, "next"):
                next_caption = _collect_menu_choices(cur.next)
                if not menu_caption:
                    menu_caption = next_caption

            is_menu_node = bool(cur and cur.__class__.__name__ == "Menu")
            if is_menu_node and menu_caption:
                clean_what = menu_caption

            # Keep option identity alongside the legacy text list.  A say
            # callback can expose a following menu, so inspect that menu when
            # the current node itself is not the menu container.
            choice_menu = cur if is_menu_node else (
                cur.next if cur and getattr(cur.next, "__class__", None).__name__ == "Menu"
                else None)
            choice_segments_builder = globals().get(
                "_translator_menu_choice_segments")
            choice_segments = (choice_segments_builder(
                renpy, choice_menu, choices)
                if callable(choice_segments_builder) else [])

            if not clean_what and not choices:
                return

            # AST choices here are for pretranslation. The updated menu screen
            # decides which buttons are currently visible.
            menu_active = False

            msg = {
                "type": "current",
                "session_id": _translator_session_id,
                "state_version": _translator_next_state_version(),
                "node_id": _translator_menu_id(cur) if cur is not None else "",
                "who": _translator_normalize_speaker(who) if who else "",
                "character_id": character_id if who else "",
                "what": clean_what,
                "italic": is_italic,
                "choices": choices,
                "menu_active": menu_active,
            }
            _translator_reveal_raw = what
            parser = getattr(getattr(renpy,'character',None),'DialogueTextTags',None)
            if parser is not None and not choices:
                parsed = parser(what)
                msg['reveal_source_end'] = _translator_reveal_offset(parsed.text,parsed.pause_end[0])
            msg["current_segment"] = _translator_script_segment(renpy, cur, clean_what)
            msg["history_position"] = _translator_history_position(renpy, cur)
            msg["native_history"] = _translator_native_history(renpy)
            if choice_segments:
                msg["choice_segments"] = choice_segments
            msg = _translator_remember_current(msg)
            if clean_what:
                _translator_last_visible_signature = (msg["who"], clean_what)

            _translator_deliver_current(renpy, cur, msg)
        elif event == "show":
            if 'end' in kwargs:
                _translator_refresh_reveal(renpy,kwargs)
        elif event in ("show_done", "slow_done"):
            _translator_refresh_reveal(renpy,kwargs)
            _translator_refresh_visible_who(renpy)
            _translator_refresh_typography(renpy)
        elif event == "end":
            _translator_last_current_msg = None
            _translator_reveal_raw = ""
            _translator_last_visible_signature = None

    try:
        if hasattr(config, "periodic_callbacks"):
            config.periodic_callbacks.append(_translator_drain_main_thread_queue)
        config.all_character_callbacks.append(_translator_callback)

        import renpy as _translator_renpy
        _translator_exception_release = _translator_install_exception_guard(
            _translator_renpy, _translator_suspend_error_capture)
        _translator_install_display_capture(_translator_renpy)
        if not getattr(_translator_renpy.exports.menu, "_renpylens_wrapper", False):
            _translator_original_menu = _translator_renpy.exports.menu
            _translator_menu_wrapper._renpylens_wrapper = True
            _translator_renpy.exports.menu = _translator_menu_wrapper

        if hasattr(config, "start_interact_callbacks"):
            config.start_interact_callbacks.append(_translator_interact_callback)
        elif hasattr(config, "interact_callbacks"):
            config.interact_callbacks.append(_translator_interact_callback)

        if hasattr(config, "needs_redraw_callbacks"):
            config.needs_redraw_callbacks.append(_translator_redraw_callback)
        elif hasattr(config, "interact_callbacks"):
            config.interact_callbacks.append(_translator_custom_screen_interact_callback)
        if hasattr(config, "after_load_callbacks"):
            config.after_load_callbacks.append(
                lambda: _translator_invalidate_route("load")
            )
        if hasattr(config, "start_callbacks"):
            config.start_callbacks.append(
                lambda: _translator_invalidate_route("start")
            )
    except Exception:
        pass

    _translator_start_thread(_translator_control_server)
