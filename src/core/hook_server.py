"""Bounded standard-library game bridge server (EOF and Flash NUL framing)."""
import errno
import selectors
import json
import queue
import socket
import threading
import time
from core.hook_protocol import HookProtocol
from core import logging as journal
from core.hook_backlog import coalesce_pending, batch_reading_packets, _current as coalescible_current
from collections import deque
from contextlib import ExitStack, contextmanager
from core.packet_queue import DecodedPacket, DispatchItem, PacketQueue


_PACKET_KINDS = frozenset("""
    current visible_page text_reveal hook_ready runtime_ready font_update font_resource prefetch branch_prefetch
    route_invalidated menu_selected reading_seen reading_progress reading_index
    reading_catalog reading_complete reading_unavailable presentation_snapshot presentation_result capture_failed
""".split())


class _DisplayPage(dict):
    # The host callback hands this object to another thread. An attribute
    # survives the handoff without adding a member to the serialized page.
    __slots__ = ('_host_trace_id',)


def _port_unavailable(error):
    # Winsock also reports access denied for some reserved or exclusive ports.
    return error.errno == errno.EADDRINUSE or getattr(error, 'winerror', None) in (10013, 10048)


class HookServer:
    def __init__(self, port=19876):
        self.port = port
        self.requested_port = port
        self.protocol = HookProtocol()
        self._stop = threading.Event()
        self.error_string = ""
        self._sessions = {}
        self._connections_lock = threading.Lock()
        self._outbound = queue.Queue()
        self._dispatch = {name:PacketQueue(16*1024*1024, maxsize=64)
                          for name in ('presentation','presentation_ack','records','foreground')}
        self._dispatch['text']=PacketQueue(16*1024*1024)
        self._dispatch['display']=queue.Queue(maxsize=1)
        self._dispatch_threads = []
        self._lifecycle = None
        self._display_barrier = None
        self._projection_progress = threading.Condition()
        self._projected_at = 0.0
        self._visible_lock = self.protocol._visible_lock
        self._trace_epoch = object()
        self.visible_port = None
        self.on_visible_pack_page = None

    def has_seen_live_page(self, session_id, page_key):
        return self.protocol.has_seen_live_page(session_id, page_key)

    def send_session(self, session_id, payload):
        """Queue a control message on the game's persistent Flash socket."""
        from flash_presentation import control_packet
        with self._connections_lock:
            connection = self._sessions.get(session_id)
        if connection is None:
            return False, 'The game text connection ended'
        self._outbound.put((connection,control_packet(payload)+b'\0'))
        return True, None

    def _receive(self, connection, packet, *, accepted_at=None, first_read_at=None, visible_only=False, enqueue=None,
                 route_ordered=False):
        enqueue = self._put_reliable if enqueue is None else enqueue
        received_at = time.time()
        received_clock = time.perf_counter()
        try:
            value = json.loads(packet.decode('utf-8'))
        except (ValueError, UnicodeError) as error:
            if packet:
                journal.emit('game','hook.packet_invalid',level='WARNING',error_code=type(error).__name__)
            return
        if not isinstance(value, dict) or not self.protocol.accept_wire_message(value):
            return
        if not self.protocol.accept_rpgmaker_connection(value):
            return
        kind = value.get('type')
        if (not route_ordered and value.get('engine') in ('rpgmaker_mv', 'rpgmaker_mz')
                and 'route_revision' in value and kind in
                ('current','prefetch','branch_prefetch','menu_selected','route_invalidated')):
            with self._visible_lock:
                ready = self.protocol.rpgmaker_routes.receive(value['route_revision'],
                    kind in ('menu_selected','route_invalidated'), packet)
            for row in ready:
                self._receive(connection,row,accepted_at=accepted_at,first_read_at=first_read_at,
                              visible_only=visible_only,enqueue=enqueue,route_ordered=True)
            return
        # These are consumer-generated annotations; wire input cannot supply them.
        value.pop('_queued_currents', None)
        value.pop('_display_suppressed', None)
        kind = value.get('type')
        if not isinstance(kind, str):
            kind = None
        if visible_only and (kind != 'visible_page' or not value.get('story_scope')):
            return
        history_ack, size = self.protocol.restore_archive_history(value, len(packet))
        if size is None:
            return history_ack
        if value.get('engine') == 'flash_avm1':
            if kind == 'current':
                self.protocol.prepare_flash_current(value)
            session = value.get('session_id')
            if session and (not self.protocol.expected_session or session == self.protocol.expected_session):
                with self._connections_lock:
                    self._sessions[session] = connection
        latest = self.protocol.visible_page
        if (kind in ('prefetch','branch_prefetch') and latest
                and latest[0]==(value.get('session_id'),value.get('graph_id'))
                and type(value.get('state_version')) is int and value['state_version']<latest[1]):
            # Predictions carry no completed visits. A stale forecast need
            # not compete for the socket reader's bounded dispatch queues.
            return
        compact=kind=='visible_page'
        if compact:
            value['type']='current'
        sent_at = value.get('wire_sent_at') if kind in ('current', 'visible_page') else None
        wire_timing = {'monotonic_ms': round(received_clock*1000)}
        if type(sent_at) is float and 0 <= received_at - sent_at <= 60:
            wire_timing.update(wire_ms=round((received_at - sent_at)*1000),
                               receive_clock=received_clock, packet_bytes=len(packet))
            connected_at = value.get('wire_connected_at')
            if type(connected_at) is float and sent_at <= connected_at <= received_at:
                wire_timing['connect_ms'] = round((connected_at - sent_at) * 1000)
            if accepted_at is not None and first_read_at is not None:
                wire_timing.update(
                    send_to_accept_ms=round((accepted_at - sent_at) * 1000),
                    accept_to_first_read_ms=round((first_read_at - accepted_at) * 1000),
                    first_read_to_frame_ms=round((received_at - first_read_at) * 1000))
        packed = (kind in ('current','visible_page') and value.get('render_pack')==1 and coalescible_current(value)
                  and (not self.protocol.expected_session or self.protocol.expected_session==value['session_id']))
        decoded = DecodedPacket(value, size)
        received = time.monotonic()
        session = value.get('session_id')
        with self._visible_lock:
            if self.protocol.expected_session and session != self.protocol.expected_session:
                return
            if kind == 'hook_ready':
                identity = (session, value.get('graph_id'), value.get('control_port'))
                if identity != getattr(self, '_wire_ready_identity', None):
                    self._wire_ready_identity = identity
                    self._trace_epoch = object()
                    self.protocol._seen_live_pages.clear()
                    self.protocol.visible_page = None
                    self.protocol._ready_runtime = None
                    journal.forget_page_traces(value.get('session_id'))
            trace_id = journal.packet_trace(value, kind, self._trace_epoch)
            if packed:
                scope=(value['session_id'],value['graph_id'])
                latest=self.protocol.visible_page
                if latest is None or latest[0]!=scope or value['state_version']>latest[1]:
                    self.protocol.visible_page=(scope,value['state_version'])
            current=(not packed or self.protocol.visible_page[1]==value['state_version'])
            receipt = (session,value.get('graph_id'),value.get('state_version')) if packed else None
            if receipt and not all(isinstance(key,str) and len(key)<=256 for key in receipt[:2]):
                receipt = None
            # Story display and archive use independent sockets. Whichever
            # complete v2 page arrives first owns display. Register it before
            # foreground dispatch so the other lane only archives the visit.
            story_page = (receipt is not None and value.get('live_page_protocol') == 2
                          and bool(value.get('story_scope')) and bool(value.get('script_node'))
                          and isinstance(value.get('native_history'), dict)
                          and isinstance(value['native_history'].get('entries'), list))
            first_story = story_page and receipt not in self.protocol._seen_live_pages
            if (compact or first_story) and receipt and current:
                self.protocol._remember_live_page(receipt, bool(value.get('story_scope') or self.protocol.runtime_ready_for(value)))
            if (packed and value.get('live_page_protocol')==2 and not value.get('story_scope')
                    and not self.protocol._seen_live_pages.get(receipt)):
                value.pop('live_page_protocol',None)
            barrier = self._display_barrier
            dependency = barrier[1] if barrier and barrier[0] == session else None
            item = DispatchItem(packet, kind, received, dependency, None, trace_id, decoded)
            boundary = kind in ('hook_ready','runtime_ready','menu_selected','route_invalidated')
            if boundary:
                drained, committed = threading.Event(), threading.Event()
                self._display_barrier=(session,committed)
                if kind in ('hook_ready','runtime_ready'):
                    self._lifecycle=(session,committed)
            archive = packed and not compact and value.get('live_page_protocol') == 2
            publish = first_story if story_page else not archive and (not compact or packed)
            if coalescible_current(value) and publish and current:
                display=self._dispatch['display']
                with display.mutex:
                    # Keep the displaced page alive until we leave the short lock.
                    displaced = display.queue.pop() if display.queue else None
                    if displaced is None:
                        display.unfinished_tasks+=1
                    display.queue.append(item)
                    display.not_empty.notify()
        if compact:
            if packed and current:
                journal.emit('game','hook.visible_received',trace_id=trace_id,runtime_session=value['session_id'],
                             graph_id=value['graph_id'],state_version=value['state_version'],
                             dedicated=visible_only,**wire_timing)
            return
        if kind=='current':
            position=value.get('history_position')
            history=value.get('native_history')
            journal.emit('game','hook.current_received',trace_id=trace_id,runtime_session=value.get('session_id'),
                expected_runtime_session=self.protocol.expected_session,
                graph_id=value.get('graph_id'),state_version=value.get('state_version'),event_seq=value.get('event_seq'),
                menu_active=bool(value.get('menu_active')),rollback=bool(position.get('rollback')) if isinstance(position,dict) else False,
                native_history_count=len(history.get('entries') or ()) if isinstance(history,dict) else 0,
                choice_count=len(value.get('choice_segments') or value.get('choices') or ()),
                coalescible=bool(coalescible_current(value)),render_pack=1 if packed else 0,**wire_timing)
        if kind=='font_update':
            journal.emit('game','hook.font_refinement_received',state_version=value.get('state_version'),
                         event_seq=value.get('event_seq'),runtime_session=value.get('session_id'))
        lane = {'presentation_snapshot':'presentation', 'presentation_result':'presentation_ack'}.get(kind,'text')
        if kind and kind.startswith('reading_'):
            lane='records'
            ready=self._lifecycle
            dependency=ready[1] if ready and ready[0]==session else None
            item=item._replace(dependency=dependency)
        elif lane == 'presentation_ack':
            item=item._replace(dependency=None)
        elif lane == 'text':
            # Both readers of the stream see the same navigation boundaries. A
            # control callback runs after preceding visits and before the next
            # projection. Ordinary current callbacks never gate another page.
            if boundary:
                enqueue('foreground',item._replace(completion=drained))
                item=item._replace(dependency=drained, completion=committed)
            else:
                enqueue('foreground',item)
                item=item._replace(dependency=None)
        enqueue(lane,item)
        return history_ack

    def _put_reliable(self, lane, item):
        incoming=self._dispatch[lane]
        try:
            incoming.put_nowait(item)
            return
        except queue.Full:
            pass
        packet_kind=item.kind if item.kind in _PACKET_KINDS else 'other'
        with journal.scope(trace_id=item.trace_id, packet_kind=packet_kind, packet_type=packet_kind), self._compact_dispatch(lane):
            while not self._stop.is_set():
                try:
                    incoming.put(item,timeout=.05)
                    break
                except queue.Full:
                    continue

    @contextmanager
    def _compact_dispatch(self, lane):
        """Time backpressure while the consumer makes room and merges its detached batch."""
        started=time.monotonic()
        try:
            yield
        finally:
            elapsed=time.monotonic()-started
            if elapsed >= .05:
                journal.emit('game','hook.reader_backpressure',lane=lane,duration_ms=round(elapsed*1000))

    def _dispatch_packets(self, lane):
        incoming = self._dispatch[lane]
        pending=deque()
        last_archive_current=0.0
        while not self._stop.is_set():
            if not pending:
                try:pending.append(incoming.get(timeout=.05))
                except queue.Empty:continue
            if lane in ('text','records','foreground'):
                # A slow callback can outlive its original batch. Reconsider
                # the remaining snapshots with new arrivals before painting
                # another stale page. Both buffers remain bounded.
                remaining_bytes=incoming.max_bytes-sum(item.packet.size for item in pending)
                arrivals=incoming.take_pending(128-len(pending),remaining_bytes)
                if arrivals:
                    pending.extend(arrivals)
                    if lane=='records':
                        selected,removed=batch_reading_packets(pending)
                    elif lane=='text' and any(item.kind=='font_update' for item in pending):
                        # Projection and archive can batch different windows. A refinement
                        # still needs its own callback if projection already published that page.
                        selected,removed=coalesce_pending(pending,keep_font_updates=True)
                    else:
                        selected,removed=coalesce_pending(pending)
                    pending=deque(selected)
                    del arrivals, selected
                    for _ in range(removed):incoming.task_done()
                    if removed:
                        event='hook.reading_batched' if lane=='records' else 'hook.current_coalesced'
                        journal.emit('game',event,lane=lane,count=removed)
                    elif lane=='text' and time.monotonic()-pending[0].received>.1:
                        from collections import Counter
                        kinds=Counter(item.kind if item.kind in _PACKET_KINDS else 'other' for item in pending)
                        if kinds['current']>1:
                            journal.emit('game','hook.backlog_barriers',pending=len(pending),packet_types=dict(kinds))
            item = pending.popleft()
            kind,received=item.kind,item.received
            dependency,completion=item.dependency,item.completion
            trace_id,packet=item.trace_id,item.packet
            packet_kind = kind if isinstance(kind, str) and kind in _PACKET_KINDS else 'other'
            try:
                while dependency and not dependency.wait(.05):
                    if self._stop.is_set():return
                if lane=='text' and kind in ('prefetch','branch_prefetch','font_update'):
                    # A forecast/refinement may only act on an observed current.
                    with self._projection_progress:
                        while self._projected_at < last_archive_current and not self._stop.is_set():
                            self._projection_progress.wait(.05)
                if self._stop.is_set():return
                started = time.monotonic()
                actual_lane = lane
                with journal.scope(trace_id=trace_id):
                    page = packet.message
                    if self.protocol.expected_session and page.get('session_id') != self.protocol.expected_session:
                        continue
                    if lane=='display':
                        if self.on_visible_pack_page and page.get('render_pack')==1:
                            host_page = _DisplayPage(page)
                            host_page._host_trace_id = trace_id
                            self.on_visible_pack_page(host_page)
                        else:
                            self.protocol.fast_current_received.emit(dict(page))
                    elif lane=='foreground':
                        if kind=='current':
                            if page.get('render_pack')!=1:
                                actual_lane='display'
                            self.protocol.emit_current_text(page)
                    else:
                        self.protocol.receive_packet(packet)
                elapsed = time.monotonic()-started
                if elapsed >= .05 or started-received >= .05:
                    journal.emit('game','hook.dispatch_delayed',packet_type=packet_kind,packet_kind=packet_kind,
                                 trace_id=trace_id,lane=actual_lane,
                                 queue_ms=round((started-received)*1000),duration_ms=round(elapsed*1000))
            except Exception as error:
                journal.exception('game','hook.dispatch_failed',error,packet_type=packet_kind,lane=lane)
            finally:
                if kind=='current':
                    if lane=='text':
                        last_archive_current=received
                    elif lane=='foreground':
                        with self._projection_progress:
                            self._projected_at=max(self._projected_at,received)
                            self._projection_progress.notify_all()
                if completion:completion.set()
                incoming.task_done()

    @staticmethod
    def _bind_fallback_listener(control_probe):
        for _ in range(8):
            listener = socket.socket()
            try:
                listener.bind(('127.0.0.1', 0))
                control_port = listener.getsockname()[1] + 1
                if control_port <= 65535:
                    control_probe.bind(('127.0.0.1', control_port))
                    return listener
            except OSError as error:
                if not _port_unavailable(error):
                    listener.close()
                    raise
            listener.close()
        raise OSError(errno.EADDRINUSE, 'No available pair of game bridge and control ports')

    @staticmethod
    def _listen_for_visible_pages():
        visible = socket.socket()
        try:
            visible.bind(('127.0.0.1', 0))
            visible.listen(32)
            visible.setblocking(False)
        except OSError as exc:
            visible.close()
            journal.exception('game', 'hook.visible_listener_failed', exc)
            return None
        return visible

    def start(self):
        started = time.perf_counter()
        preferred_port = self.port
        with ExitStack() as reservations:
            control_probe = reservations.enter_context(socket.socket())
            self._listener = socket.socket()
            try:
                try:
                    self._listener.bind(('127.0.0.1', preferred_port))
                    control_port = self._listener.getsockname()[1] + 1
                    if control_port > 65535:
                        raise OSError(errno.EADDRINUSE, 'No adjacent game control port')
                    control_probe.bind(('127.0.0.1', control_port))
                except OSError as error:
                    if not _port_unavailable(error):
                        raise
                    self._listener.close()
                    self._listener = self._bind_fallback_listener(control_probe)
                self._listener.listen(32)
                self._listener.setblocking(False)
                self.port = self._listener.getsockname()[1]
            except OSError as exc:
                journal.exception('game', 'hook.listen_failed', exc, port=preferred_port)
                self.error_string = str(exc)
                self._listener.close()
                return False
            # RPG Maker owns the adjacent port. Reserve it for preferred and
            # fallback listeners alike until the OS has placed our visible one.
            visible = self._listen_for_visible_pages()
        if preferred_port and self.port != preferred_port:
            journal.emit('game', 'hook.port_fallback', preferred_port=preferred_port, port=self.port)
        for lane in self._dispatch:
            worker=threading.Thread(target=self._dispatch_packets,args=(lane,),daemon=True,name='game-bridge-'+lane)
            self._dispatch_threads.append(worker)
            worker.start()
        self._thread = threading.Thread(target=self._run, args=(self._listener,), daemon=True, name="game-bridge")
        self._thread.start()
        if visible is not None:
            self.visible_port = visible.getsockname()[1]
            self._visible_thread = threading.Thread(target=self._run,args=(visible,True),daemon=True,name='game-bridge-visible')
            self._visible_thread.start()
        now = time.perf_counter()
        journal.emit("game", "hook.listening", port=self.port, duration_ms=round((now-started)*1000),
                     monotonic_ms=round(now*1000))
        return True

    def _run(self, listener, visible_only=False):
        with selectors.DefaultSelector() as selector:
            selector.register(listener, selectors.EVENT_READ, None)
            paused = {}
            waiting = {lane:deque() for lane in self._dispatch}

            def close(conn):
                with self._connections_lock:
                    self._sessions = {session:client for session,client in self._sessions.items() if client is not conn}
                conn.close()

            def drain(conn, state):
                def enqueue(lane, item):
                    staged = waiting[lane]
                    if not staged:
                        try:
                            self._dispatch[lane].put_nowait(item)
                            return
                        except queue.Full:
                            with self._compact_dispatch(lane):
                                pass
                    staged.append((state,item))
                    state['pending'] += 1
                buffer = state['input']
                while not state['pending']:
                    if b'\0' in buffer:
                        index = buffer.index(0)
                        self._receive(conn, bytes(buffer[:index]), visible_only=visible_only, enqueue=enqueue)
                        del buffer[:index+1]
                    elif state['eof'] and buffer:
                        receipt = self._receive(conn, bytes(buffer), accepted_at=state['accepted_at'],
                                                first_read_at=state['first_read_at'], visible_only=visible_only,
                                                enqueue=enqueue)
                        buffer.clear()
                        if receipt:
                            try:
                                conn.send(receipt)
                            except OSError:
                                pass
                    else:
                        return True
                return False
            try:
                while not self._stop.is_set():
                    for lane, staged in waiting.items():
                        while staged:
                            state,item = staged[0]
                            try:
                                self._dispatch[lane].put_nowait(item)
                            except queue.Full:
                                break
                            staged.popleft()
                            state['pending'] -= 1
                    for conn, state in tuple(paused.items()):
                        if drain(conn, state):
                            del paused[conn]
                            if state['eof']:
                                close(conn)
                            else:
                                selector.register(conn,selectors.EVENT_READ |
                                    (selectors.EVENT_WRITE if state['output'] else 0), state)
                    while not visible_only:
                        try: connection,packet = self._outbound.get_nowait()
                        except queue.Empty: break
                        try:
                            key = selector.get_key(connection)
                            key.data['output'].extend(packet)
                            selector.modify(connection,selectors.EVENT_READ|selectors.EVENT_WRITE,key.data)
                        except KeyError:
                            if connection in paused:
                                paused[connection]['output'].extend(packet)
                    for key, events in selector.select(timeout=.05):
                        if key.fileobj is listener:
                            conn, _ = listener.accept()
                            if len(selector.get_map()) + len(paused) > 32:
                                conn.close()
                                continue
                            conn.setblocking(False)
                            selector.register(conn, selectors.EVENT_READ,
                                {'input':bytearray(),'output':bytearray(),'accepted_at':time.time(),
                                 'first_read_at':None,'eof':False,'pending':0})
                            continue
                        conn, buffer = key.fileobj, key.data['input']
                        try:
                            if events & selectors.EVENT_WRITE:
                                pending = key.data['output']
                                if pending:
                                    del pending[:conn.send(pending)]
                                if not pending:
                                    selector.modify(conn,selectors.EVENT_READ,key.data)
                            if not events & selectors.EVENT_READ:
                                continue
                            chunk = conn.recv(65536)
                            if chunk:
                                if key.data['first_read_at'] is None:
                                    key.data['first_read_at'] = time.time()
                                buffer.extend(chunk)
                            else:
                                key.data['eof'] = True
                            if len(buffer) <= 32*1024*1024:
                                if not drain(conn,key.data):
                                    selector.unregister(conn)
                                    paused[conn] = key.data
                                    continue
                                if chunk:
                                    continue
                        except BlockingIOError:
                            continue
                        except (OSError, ValueError, TypeError) as exc:
                            journal.emit("game", "hook.connection_error", level="WARNING", error_code=type(exc).__name__)
                            self.error_string = str(exc)
                        selector.unregister(conn)
                        close(conn)
            finally:
                for key in tuple(selector.get_map().values()):
                    key.fileobj.close()
                for connection in paused:
                    connection.close()
                if not visible_only:
                    with self._connections_lock:
                        self._sessions.clear()

    def stop(self):
        self._stop.set()
        if hasattr(self, "_thread"):
            self._thread.join(timeout=2)
        if hasattr(self, '_visible_thread'):
            self._visible_thread.join(timeout=2)
        for worker in self._dispatch_threads:
            if worker is not threading.current_thread():worker.join(timeout=2)
