"""Optional graph data. The engine thread only reads a published snapshot."""
import os
import re
import threading
import errno
import json

from .guest_cache import guest_io_path, _open_binary_read


FORMAT = 1


def compatible_snapshot(graph, content):
    if not (isinstance(graph, dict) and graph.get('format') == FORMAT and graph.get('content') == content
            and graph.get('graph_id') and isinstance(graph.get('edges'), dict)
            and isinstance(graph.get('calls'), dict)):
        return False
    return (all(isinstance(edges,dict) and all(isinstance(edge,dict) and edge.get('target') and edge.get('id')
                for edge in edges.values()) for edges in graph['edges'].values())
            and all(isinstance(calls,dict) and all(isinstance(names,list) for names in calls.values())
                    for calls in graph['calls'].values()))


class ForecastGraph(object):
    def __init__(self, descriptor):
        self.descriptor = descriptor
        self._snapshot = {}
        self.status = 'waiting'
        self._stop = threading.Event()
        self._publication = threading.Lock()
        self.worker = threading.Thread(target=self._run, name='renpylens-forecast-graph')
        self.worker.daemon = True
        self.worker.start()

    @classmethod
    def bind(cls, previous, descriptor):
        if previous is not None:
            if (descriptor and not previous._stop.is_set() and previous.worker.is_alive() and
                    all(previous.descriptor.get(k) == descriptor.get(k) for k in ('verified', 'graphs', 'host_pid'))):
                return previous
            previous.close()
        return cls(descriptor) if descriptor else None

    def close(self):
        with self._publication:
            self._stop.set()

    @property
    def snapshot(self):
        return {} if self._stop.is_set() else self._snapshot

    def _publish(self, status, snapshot=None):
        previous = None
        with self._publication:
            if not self._stop.is_set():
                if status in ('missing', 'corrupt', 'incompatible'):
                    snapshot = {}
                if snapshot is not None:
                    previous, self._snapshot = self._snapshot, snapshot
                self.status = status
        # Releasing the old graph can be expensive and must occur off-lock.
        del previous

    def _run(self):
        # Hold the original process object so PID reuse cannot extend a lease.
        pid = self.descriptor.get('host_pid')
        handle = None
        if os.name == 'nt' and pid:
            import ctypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.OpenProcess.restype = ctypes.c_void_p
            kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            handle = kernel.OpenProcess(0x00100000, False, pid)
            if not handle and ctypes.get_last_error() == 87:
                return
        try:
            self.watch(lambda: handle and kernel.WaitForSingleObject(handle, 0) == 0)
        finally:
            if handle:
                kernel.CloseHandle(handle)
            if self._stop.is_set() or handle:
                with self._publication:
                    previous, self._snapshot = self._snapshot, {}
                del previous

    def watch(self, disconnected):
        path = None
        previous = None
        delay = .1
        while not self._stop.is_set() and not disconnected():
            try:
                if path is None:
                    with _open_binary_read(guest_io_path(self.descriptor['verified'])) as stream:
                        marker = json.loads(stream.read().decode('utf-8'))
                    content = marker.get('content') if isinstance(marker, dict) else None
                    if not isinstance(content, type(u'')) or not re.match(r'^C_[0-9a-f]{64}\Z', content):
                        self._publish('incompatible')
                        self._stop.wait(1)
                        continue
                    path = guest_io_path(os.path.join(self.descriptor['graphs'], content + '.json'))
                stat = os.stat(path)
                stamp = getattr(stat, 'st_mtime_ns', stat.st_mtime), stat.st_size, stat.st_ino
                if stamp != previous:
                    with _open_binary_read(path) as stream:
                        data = stream.read()
                    if self._stop.is_set():
                        return
                    try:
                        graph = json.loads(data.decode('utf-8'))
                    except ValueError:
                        self._publish('corrupt')
                    else:
                        if compatible_snapshot(graph, content):
                            self._publish('ready', graph)
                        else:
                            self._publish('incompatible')
                    previous = stamp
                delay = 1
            except (IOError, OSError) as error:
                self._publish('missing' if error.errno == errno.ENOENT else 'io_error')
                previous = None
                delay = min(2, delay * 2)
            except ValueError:
                self._publish('corrupt')
                delay = 1
            self._stop.wait(delay)
