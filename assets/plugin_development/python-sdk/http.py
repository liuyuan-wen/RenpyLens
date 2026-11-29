"""Generation-owned HTTP connections, with per-call cookie isolation."""
import threading
import httpx


class HttpClient:
    def __init__(self):
        self._lock=threading.Lock()
        self._idle=[]
        self._closed=False

    def request(self, method, url, **kwargs):
        with self._lock:
            if self._closed:raise RuntimeError('HTTP client is closed')
            client=self._idle.pop() if self._idle else None
        if client is None:client=httpx.Client()
        with self._lock:closed=self._closed
        if closed:
            client.close()
            raise RuntimeError('HTTP client is closed')
        try:
            # A checkout is exclusive: redirect cookies work during this call,
            # while separate invocations retain the SDK's stateless behavior.
            return client.request(method,url,**kwargs)
        finally:
            client.cookies.clear()
            with self._lock:
                retain=not self._closed and len(self._idle)<4
                if retain:self._idle.append(client)
            if not retain:client.close()

    def close(self):
        with self._lock:
            self._closed=True
            clients,self._idle=self._idle,[]
        for client in clients:client.close()
