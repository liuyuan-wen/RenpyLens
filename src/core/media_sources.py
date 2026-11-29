"""Discover compatible, running media sources through the public service port."""
from collections.abc import Mapping
from core import logging as journal


class Source:
    def __init__(self, service, owner): self.service, self.owner = service, owner
    def search(self, query, check):
        check()
        result = self.service.call('search', {'query':query}, provider=self.owner)
        check()
        return result
    def from_steam(self, steam_id, check):
        check()
        return self.service.call('search', {'query':steam_id,'steam_id':steam_id}, provider=self.owner)
    def fetch(self, external_id, check):
        check()
        result = self.service.call('fetch', {'external_id':external_id}, provider=self.owner)
        check()
        return result['match'],result['items'],result['linked_steam']


class MediaSources(Mapping):
    def __init__(self, context): self.service = context.require('library.media.source')
    def available(self):
        result = {}
        for owner in self.service.providers():
            try:
                info = self.service.call('info', {}, provider=owner)
                if info['id'] in result: raise ValueError('Duplicate media source ID: '+info['id'])
                result[info['id']] = {**info,'owner':owner}
            except Exception as error:
                journal.exception('library','media.provider_failed',error,plugin_id=owner)
        return result
    def __iter__(self): return iter(self.available())
    def __len__(self): return len(self.available())
    def __getitem__(self, key): return Source(self.service,self.available()[key]['owner'])
