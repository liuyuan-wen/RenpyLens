"""Schema-declared method adapters for Python consumers of JSON services."""
from .services_generated import SERVICES


class JsonPort:
    def __init__(self, service, prefix='', bound=None):
        self.service, self.prefix, self.bound = service, prefix, dict(bound or {})
        self.contract = SERVICES[service.service]

    def __getattr__(self, name):
        method = self.prefix + name
        if name.startswith('_') or method not in self.contract['methods']:
            raise AttributeError(name)
        positional = self.contract.get('signatures', {}).get(method, [])
        def invoke(*args, **kwargs):
            if len(args) > len(positional): raise TypeError('Too many positional arguments for ' + method)
            if set(positional[:len(args)]) & kwargs.keys(): raise TypeError('Duplicate arguments for ' + method)
            return self.service.call(method, {**self.bound, **dict(zip(positional, args)), **kwargs})
        return invoke
