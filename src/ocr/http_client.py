"""A pooled cloud transport whose synchronous caller can cancel pending I/O."""
import asyncio
from concurrent.futures import TimeoutError, CancelledError
from functools import partial
import threading
from types import SimpleNamespace

import httpx


class CloudHttp:
    def __init__(self, *, transport=None):
        self.transport = transport
        self.lock = threading.Lock()
        self.loop = self.thread = self.client = None
        self.closed = threading.Event()
        self.requests = set()

    async def _request(self, method, url, kwargs):
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=120, transport=self.transport)
        return await self.client.request(method, url, **kwargs)

    def request(self, method, url, *, cancel=None, **kwargs):
        with self.lock:
            if self.closed.is_set(): raise InterruptedError()
            if self.loop is None:
                self.loop = asyncio.new_event_loop()
                self.thread = threading.Thread(target=self.loop.run_forever, name='ocr-http', daemon=True)
                self.thread.start()
            future = asyncio.run_coroutine_threadsafe(self._request(method, url, kwargs), self.loop)
            self.requests.add(future)
        try:
            while True:
                if self.closed.is_set() or (cancel is not None and cancel.is_set()):
                    future.cancel()
                    raise InterruptedError()
                try: return future.result(.05)
                except TimeoutError:
                    if future.done(): return future.result()
                except CancelledError:
                    raise InterruptedError() from None
        finally:
            with self.lock: self.requests.discard(future)

    def scoped(self, cancel=None):
        return SimpleNamespace(post=partial(self.request, 'POST', cancel=cancel),
                               get=partial(self.request, 'GET', cancel=cancel))

    def close(self):
        with self.lock:
            if self.closed.is_set(): return
            self.closed.set()
            for request in self.requests: request.cancel()
            loop, thread = self.loop, self.thread
        if loop is None: return
        async def drain():
            tasks = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
            for task in tasks: task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self.client is not None: await self.client.aclose()
        asyncio.run_coroutine_threadsafe(drain(), loop).result(5)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(5)
        loop.close()
