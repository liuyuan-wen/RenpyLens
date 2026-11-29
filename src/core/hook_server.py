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
from core.hook_backlog import coalesce_pending, batch_reading_seen, _current as coalescible_current
from collections import deque
from contextlib import ExitStack
from core.packet_queue import PacketQueue


def _port_unavailable(error):
    # Winsock also reports access denied for some reserved or exclusive ports.
    return error.errno == errno.EADDRINUSE or getattr(error, 'winerror', None) in (10013, 10048)


class HookServer:
    def __init__(self, port=19876):
        self.port = port
        self.protocol = HookProtocol()
        self._stop = threading.Event()
        self.error_string = ""
        self._sessions = {}
        self._connections_lock = threading.Lock()
        self._outbound = queue.Queue()
        self._dispatch = {name:queue.Queue(maxsize=64)
                          for name in ('text','presentation','presentation_ack','records','foreground')}
        self._dispatch['text']=PacketQueue(16*1024*1024)
        self._dispatch['display']=queue.Queue(maxsize=1)
        self._dispatch_threads = []
        self._lifecycle = None
        self._live_page_seen = None
        self._visible_lock = threading.Lock()
        self.visible_port = None
        self.on_visible_pack_page = None

    def send_session(self, session_id, payload):
        """Queue a control message on the game's persistent Flash socket."""
        from flash_presentation import control_packet
        with self._connections_lock:
            connection = self._sessions.get(session_id)
        if connection is None:
            return False, 'The game text connection ended'
        self._outbound.put((connection,control_packet(payload)+b'\0'))
        return True, None

    def _receive(self, connection, packet, *, accepted_at=None, first_read_at=None, visible_only=False):
        received_at = time.time()
        received_clock = time.perf_counter()
        try:
            value = json.loads(packet.decode('utf-8'))
        except (ValueError, UnicodeError):
            value = None
        kind = value.get('type') if isinstance(value,dict) else None
        if visible_only and (kind != 'visible_page' or not value.get('story_scope')):
            return
        if isinstance(value,dict) and value.get('engine') == 'flash_avm1':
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
        wire_timing = {}
        if type(sent_at) is float and 0 <= received_at - sent_at <= 60:
            wire_timing = {'wire_ms': round((received_at - sent_at) * 1000),
                           'receive_clock': received_clock, 'packet_bytes': len(packet)}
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
        with self._visible_lock:
            if packed:
                scope=(value['session_id'],value['graph_id'])
                latest=self.protocol.visible_page
                if latest is None or latest[0]!=scope or value['state_version']>latest[1]:
                    self.protocol.visible_page=(scope,value['state_version'])
            current=(not packed or self.protocol.visible_page[1]==value['state_version'])
            if packed and value.get('live_page_protocol')==2 and not value.get('story_scope'):
                stamp=(scope,value['state_version'])
                if compact and current and self.protocol._ready_runtime==scope:
                    self._live_page_seen=stamp
                if self._live_page_seen!=stamp:
                    value.pop('live_page_protocol',None)
                    if compact:
                        value['type']='visible_page'
                    packet=json.dumps(value,ensure_ascii=False).encode('utf-8')
                    if compact:
                        value['type']='current'
            archive = packed and not compact and value.get('live_page_protocol') == 2
            if isinstance(value,dict) and coalescible_current(value) and not archive and (not compact or packed) and current:
                display=self._dispatch['display']
                with display.mutex:
                    if display.queue:
                        display.queue.clear()
                        display.unfinished_tasks-=1
                    display.queue.append((packet,kind,time.monotonic(),None,None))
                    display.unfinished_tasks+=1
                    display.not_empty.notify()
        if compact:
            if packed and current:
                journal.emit('game','hook.visible_received',runtime_session=value['session_id'],
                             graph_id=value['graph_id'],state_version=value['state_version'],
                             dedicated=visible_only,**wire_timing)
            return
        if kind=='current':
            position=value.get('history_position')
            history=value.get('native_history')
            journal.emit('game','hook.current_received',runtime_session=value.get('session_id'),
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
        if packed:
            lane='foreground'
        dependency=completion=None
        session=value.get('session_id') if isinstance(value,dict) else None
        if kind in ('hook_ready','runtime_ready') and (not self.protocol.expected_session or session==self.protocol.expected_session):
            completion=threading.Event()
            self._lifecycle=(session,completion)
        if isinstance(kind,str) and kind.startswith('reading_'):
            lane='records'
            if self._lifecycle and self._lifecycle[0]==session:
                dependency=self._lifecycle[1]
        # Keep socket reads independent of synchronous business callbacks.
        # Ordinary packets (including lifecycle readiness) retain their order;
        # display snapshots/results cannot be held by
        # cache/translation listeners, nor can they hold up current text.
        item=(packet,kind,time.monotonic(),dependency,completion)
        blocked_since = None
        while not self._stop.is_set():
            try:
                self._dispatch[lane].put_nowait(item)
                break
            except queue.Full:
                if blocked_since is None:
                    blocked_since = time.monotonic()
                if self._compact_dispatch(lane):continue
                try:
                    self._dispatch[lane].put(item,timeout=.05)
                    break
                except queue.Full:pass
        if blocked_since is not None:
            elapsed = time.monotonic() - blocked_since
            if elapsed >= .05:
                journal.emit('game', 'hook.reader_backpressure', lane=lane, packet_type=kind,
                             duration_ms=round(elapsed*1000))

    def _compact_dispatch(self, lane):
        """Make room for newer packets without dropping ordered facts.

        Blocking the socket reader behind a full display queue prevents it
        from even receiving the page that the game has already reached.
        """
        if lane not in ('text','records','foreground'):return False
        incoming=self._dispatch[lane]
        with incoming.mutex:
            items=list(incoming.queue)
            selected,removed=(batch_reading_seen(items) if lane=='records' else coalesce_pending(items))
            if not removed:return False
            incoming.queue.clear()
            incoming.queue.extend(selected)
            if isinstance(incoming,PacketQueue):incoming.packet_bytes=sum(len(item[0]) for item in selected)
            incoming.unfinished_tasks-=removed
            incoming.not_full.notify_all()
            return True

    def _dispatch_packets(self, lane):
        incoming = self._dispatch[lane]
        pending=deque()
        while not self._stop.is_set():
            if not pending:
                try:items=[incoming.get(timeout=.05)]
                except queue.Empty:continue
                pending.extend(items)
            if lane in ('text','records','foreground'):
                # A slow callback can outlive its original batch. Reconsider
                # the remaining snapshots with new arrivals before painting
                # another stale page. Both buffers remain bounded.
                items=list(pending)
                while len(items)<128:
                    try:items.append(incoming.get_nowait())
                    except queue.Empty:break
                items,removed=(batch_reading_seen(items) if lane=='records' else coalesce_pending(items))
                for _ in range(removed):incoming.task_done()
                if removed:
                    journal.emit('game','hook.current_coalesced' if lane=='text' else 'hook.reading_batched',count=removed)
                elif lane=='text' and len(items)>1 and time.monotonic()-items[0][2]>.1:
                    from collections import Counter
                    known={'current','font_update','prefetch','branch_prefetch','menu_selected','route_invalidated','hook_ready','runtime_ready'}
                    kinds=Counter(item[1] if item[1] in known else 'other' for item in items)
                    if kinds['current']>1:
                        journal.emit('game','hook.backlog_barriers',pending=len(items),packet_types=dict(kinds))
                pending=deque(items)
            packet,kind,received,dependency,completion = pending.popleft()
            try:
                while dependency and not dependency.wait(.05):
                    if self._stop.is_set():return
                if self._stop.is_set():return
                started = time.monotonic()
                if lane=='display':
                    page=json.loads(packet)
                    if page.get('type')=='visible_page':
                        page['type']='current'
                    if self.on_visible_pack_page and page.get('render_pack')==1:
                        self.on_visible_pack_page(page)
                    else:
                        self.protocol.fast_current_received.emit(page)
                else:
                    self.protocol.receive_packet(packet)
                elapsed = time.monotonic()-started
                if elapsed >= .05 or started-received >= .05:
                    journal.emit('game','hook.dispatch_delayed',packet_type=kind,lane=lane,
                                 queue_ms=round((started-received)*1000),duration_ms=round(elapsed*1000))
            except Exception as error:
                journal.exception('game','hook.dispatch_failed',error,packet_type=kind,lane=lane)
            finally:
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
        preferred_port = self.port
        with ExitStack() as reservations:
            self._listener = socket.socket()
            try:
                try:
                    self._listener.bind(('127.0.0.1', preferred_port))
                except OSError as error:
                    if not preferred_port or not _port_unavailable(error):
                        raise
                    self._listener.close()
                    # RPG Maker binds the adjacent port. Keep it clear while allocating the visible listener.
                    control_probe = reservations.enter_context(socket.socket())
                    self._listener = self._bind_fallback_listener(control_probe)
                self._listener.listen(32)
                self._listener.setblocking(False)
                self.port = self._listener.getsockname()[1]
            except OSError as exc:
                journal.exception('game', 'hook.listen_failed', exc, port=preferred_port)
                self.error_string = str(exc)
                self._listener.close()
                return False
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
        journal.emit("game", "hook.listening", port=self.port)
        return True

    def _run(self, listener, visible_only=False):
        with selectors.DefaultSelector() as selector:
            selector.register(listener, selectors.EVENT_READ, None)
            try:
                while not self._stop.is_set():
                    while not visible_only:
                        try: connection,packet = self._outbound.get_nowait()
                        except queue.Empty: break
                        try:
                            key = selector.get_key(connection)
                            key.data['output'].extend(packet)
                            selector.modify(connection,selectors.EVENT_READ|selectors.EVENT_WRITE,key.data)
                        except KeyError: pass  # Disconnected after queuing.
                    for key, events in selector.select(timeout=.05):
                        if key.fileobj is listener:
                            conn, _ = listener.accept()
                            if len(selector.get_map()) > 32:
                                conn.close()
                                continue
                            conn.setblocking(False)
                            selector.register(conn, selectors.EVENT_READ,
                                {'input':bytearray(),'output':bytearray(),'accepted_at':time.time(),'first_read_at':None})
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
                                while b"\0" in buffer:
                                    index = buffer.index(0)
                                    self._receive(conn,bytes(buffer[:index]),visible_only=visible_only)
                                    del buffer[:index+1]
                                if len(buffer) <= 32*1024*1024:
                                    continue
                            else:
                                self._receive(conn,bytes(buffer),accepted_at=key.data['accepted_at'],
                                              first_read_at=key.data['first_read_at'],visible_only=visible_only)
                        except BlockingIOError:
                            continue
                        except (OSError, ValueError, TypeError) as exc:
                            journal.emit("game", "hook.connection_error", level="WARNING", error_code=type(exc).__name__)
                            self.error_string = str(exc)
                        selector.unregister(conn)
                        with self._connections_lock:
                            self._sessions = {session:client for session,client in self._sessions.items() if client is not conn}
                        conn.close()
            finally:
                for key in tuple(selector.get_map().values()):
                    key.fileobj.close()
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
