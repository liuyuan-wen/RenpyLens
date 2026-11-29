"""Built-in artwork sources use the same public contract as external sources."""
from core.media_providers import MediaHttp, VndbProvider, SteamProvider
from renpylens_sdk.contracts import call_cancelled, ServiceError


def source(context, provider_type, identifier, name):
    http = MediaHttp()
    context.defer(http.close)
    provider = provider_type(http)
    def check():
        cancelled = call_cancelled.get()
        if cancelled and cancelled.is_set(): raise ServiceError('CANCELLED', 'Media lookup cancelled')
    def search(params):
        if params.get('steam_id') and hasattr(provider, 'from_steam'):
            return provider.from_steam(params['steam_id'], check)
        return provider.search(params['query'], check)
    def fetch(params):
        match, items, linked = provider.fetch(params['external_id'], check)
        return {'match':match, 'items':items, 'linked_steam':linked}
    context.provide('library.media.source', {'info':lambda _:{'id':identifier,'name':name}, 'search':search, 'fetch':fetch})


def vndb(context, host): return source(context, VndbProvider, 'vndb', 'VNDB')
def steam(context, host): return source(context, SteamProvider, 'steam', 'Steam')
