"""Reading and playtime have no dependency on the selected library backend."""
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from core.texts import TextRepository
from core.player_records import PlaytimeTracker, ReadingProgress
from core.record_queries import RecordQueries
from renpylens_sdk.storage import StorageClient
from renpylens_sdk.services_generated import SERVICES
from core.service_clients.settings import SettingsClient
from builtin_plugins.domain_snapshot import DomainSnapshots


def activate(context, host):
    repository = TextRepository(SettingsClient(context).values['target_lang'],db_path=host.db_path,
        connection_factory=StorageClient(context.require('storage.database')).connect)
    context.defer(repository.close)
    details = SimpleNamespace(cache=repository,work_for=lambda game_id:game_id,sync=lambda:None,
        notify=lambda work_id,game_id:context.emit('records.changed',{'game_id':game_id}))
    playtime = PlaytimeTracker(details,recover=False)
    reading_jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix='reading-catalog')
    reading = ReadingProgress(details, known_game=lambda _: True, submit_import=reading_jobs.submit)
    context.defer(lambda: reading_jobs.shutdown(wait=True, cancel_futures=True))
    queries = RecordQueries(repository)
    if context.runtime is host.registry.runtime:
        host.components.setdefault('data',{}).update(playtime=playtime,reading=reading)
    transfer = DomainSnapshots(repository,'store.records')
    context.defer(transfer.close)
    def invoke(method, params):
        if method.startswith(('export.','import.')): return transfer.call(method,params)
        if method == 'records.recover':
            with repository.transaction() as connection:
                connection.execute('UPDATE play_sessions SET ended=1 WHERE ended=0')
            return None
        if method == 'playtime.start': params = {**params,'running':lambda:True}
        if method == 'records.delete':
            for game_id in params['game_ids']:
                reading.invalidate(game_id)
        namespace,name = method.split('.',1)
        return getattr({'playtime':playtime,'reading':reading,'records':queries}[namespace],name)(**params)
    context.provide('store.records',{method:(lambda p,m=method:invoke(m,p))
                                  for method in SERVICES['store.records']['methods']})
    context.before_stop(playtime.stop)
    context.defer(reading.invalidate)
