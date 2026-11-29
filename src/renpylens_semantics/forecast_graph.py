"""Optional graph data. The engine thread only reads a published snapshot."""
import os
import re
import threading
import time

from .render_index import read_record


FORMAT = 1


def compatible_snapshot(graph, content):
    if not (graph and graph.get('format') == FORMAT and graph.get('content') == content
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
        self.snapshot = {}
        worker = threading.Thread(target=self.watch, name='renpylens-forecast-graph')
        worker.daemon = True
        worker.start()

    def watch(self):
        path = None
        previous = None
        while True:
            if path is None:
                verified = read_record(self.descriptor['verified'])
                content = (verified or {}).get('content','')
                if re.match(r'^C_[0-9a-f]{64}$',content):
                    path = os.path.join(self.descriptor['graphs'],content+'.json')
            if path is not None:
                try:
                    stat = os.stat(path)
                    stamp = stat.st_mtime, stat.st_size, getattr(stat,'st_ino',0)
                except OSError:
                    stamp = None
                if stamp != previous:
                    graph = read_record(path) if stamp else None
                    if compatible_snapshot(graph, content):
                        self.snapshot = graph
                    else:
                        self.snapshot = {}
                    previous = stamp
            time.sleep(1)
