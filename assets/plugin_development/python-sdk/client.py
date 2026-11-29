"""Common service client for in-process and remote SDK consumers."""
from typing import Callable, Protocol, Any


class Cancellation(Protocol):
    def is_set(self) -> bool: ...


class ServiceClient:
    def __init__(self, service: str, call: Callable, providers: Callable):
        self.service = service
        self._call = call
        self._providers = providers

    def call(self, method: str, params: dict | None = None, *, provider: str | None = None,
             cancel: Cancellation | None = None, on_progress: Callable[[Any], object] | None = None) -> Any:
        from . import PluginCancelled
        from .contracts import ServiceError
        try: return self._call(method, params or {}, provider=provider, cancel=cancel, on_progress=on_progress)
        except PluginCancelled as error: raise ServiceError('CANCELLED', str(error)) from error

    def providers(self):
        return self._providers()
