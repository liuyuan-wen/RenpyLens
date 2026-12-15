"""Bound queued bridge packets by memory as well as packet count."""
import queue
from time import monotonic
from typing import NamedTuple


class DecodedPacket(NamedTuple):
    message: dict
    size: int
    visit_sizes: tuple = ()


class DispatchItem(NamedTuple):
    wire: bytes | None
    kind: str
    received: float
    dependency: object
    completion: object
    trace_id: int
    packet: DecodedPacket


def _size(item):
    return item.packet.size if isinstance(item, DispatchItem) else len(item[0])


class PacketQueue(queue.Queue):
    def __init__(self, max_bytes, maxsize=4096):
        super().__init__(maxsize)
        self.max_bytes=max_bytes
        self.packet_bytes=0

    def _put(self, item):
        self.packet_bytes+=_size(item)
        super()._put(item)

    def _get(self):
        item=super()._get()
        self.packet_bytes-=_size(item)
        return item

    def take_pending(self, limit, byte_budget):
        """Transfer a bounded prefix to the sole consumer, leaving task credits outstanding."""
        items = []
        with self.not_full:
            while self.queue and len(items) < limit:
                size = _size(self.queue[0])
                if size > byte_budget:
                    break
                items.append(self._get())
                byte_budget -= size
            if items:
                self.not_full.notify_all()
        return items

    def put(self, item, block=True, timeout=None):
        # The bridge's existing packet limit bounds a single large message.
        # Permit it alone rather than waiting forever for an impossible fit.
        size=_size(item)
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
