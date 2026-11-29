from builtin_plugins.media_sources import source, SteamProvider


def steam(context, host): return source(context, SteamProvider, 'steam', 'Steam')
