from builtin_plugins.media_sources import source, VndbProvider


def vndb(context, host): return source(context, VndbProvider, 'vndb', 'VNDB')
