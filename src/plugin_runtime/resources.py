"""Opaque binary resources granted to a caller and one selected service generation."""
import base64
import secrets
import threading

from renpylens_sdk.contracts import ServiceError, call_identity


class Resources:
    def __init__(self, runtime, *, limit=64 * 1024 * 1024):
        self.runtime, self.limit = runtime, limit
        self.items = {}
        self.lock = threading.Lock()

    def create(self, params):
        caller = call_identity.get()
        recipient = self.runtime.selected.get(params['service'])
        scope = self.runtime.scopes.get(recipient)
        if not scope or scope.cancelled.is_set():
            raise ServiceError('SERVICE_UNAVAILABLE', 'Resource recipient is unavailable')
        data = base64.b64decode(params['data'], validate=True)
        with self.lock:
            if sum(len(item[2]) for item in self.items.values() if item[0] == caller) + len(data) > self.limit:
                raise ServiceError('RESOURCE_LIMIT', 'Plugin resource allocation exceeds its limit')
            handle = secrets.token_urlsafe(24)
            self.items[handle] = (caller, (recipient, scope.generation), data)
        return {'handle':handle}

    def read(self, params):
        item = self._get(params['handle'])
        return {'data':base64.b64encode(item[2]).decode('ascii')}

    def _get(self, handle):
        with self.lock: item = self.items.get(handle)
        if item is None:
            raise ServiceError('RESOURCE_EXPIRED', 'Resource has been released')
        caller = call_identity.get()
        if caller != item[0] and (caller.plugin_id, caller.generation) != item[1]:
            raise ServiceError('RESOURCE_OWNER', 'Resource is not granted to this plugin generation')
        for owner, generation in ((item[0].plugin_id, item[0].generation), item[1]):
            scope = self.runtime.scopes.get(owner)
            if not scope or scope.generation != generation or scope.cancelled.is_set():
                raise ServiceError('RESOURCE_EXPIRED', 'Resource generation has stopped')
        return item

    def release(self, params):
        self._get(params['handle'])
        with self.lock: self.items.pop(params['handle'], None)

    def revoke(self, owner):
        with self.lock:
            self.items = {handle:item for handle,item in self.items.items()
                          if item[0].plugin_id != owner and item[1][0] != owner}

    def handlers(self):
        return {'create':self.create, 'read':self.read, 'release':self.release}
