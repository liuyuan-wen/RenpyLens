"""Bound queued bridge packets by memory as well as packet count."""
import queue
from time import monotonic


class PacketQueue(queue.Queue):
    def __init__(self, max_bytes, maxsize=4096):
        super().__init__(maxsize)
        self.max_bytes=max_bytes
        self.packet_bytes=0

    def _put(self, item):
        self.packet_bytes+=len(item[0])
        super()._put(item)

    def _get(self):
        item=super()._get()
        self.packet_bytes-=len(item[0])
        return item

    def put(self, item, block=True, timeout=None):
        # The bridge's existing packet limit bounds a single large message.
        # Permit it alone rather than waiting forever for an impossible fit.
        size=len(item[0])
        def full():
            return ((self.maxsize>0 and self._qsize()>=self.maxsize) or
                    self._qsize()>0 and self.packet_bytes+size>self.max_bytes)
        with self.not_full:
            deadline=None if timeout is None else monotonic()+timeout
            if timeout is not None and timeout<0:raise ValueError('timeout must be non-negative')
            while full():
                if not block:raise queue.Full
                remaining=None if deadline is None else deadline-monotonic()
                if remaining is not None and remaining<=0:raise queue.Full
                self.not_full.wait(remaining)
            self._put(item)
            self.unfinished_tasks+=1
            self.not_empty.notify()
