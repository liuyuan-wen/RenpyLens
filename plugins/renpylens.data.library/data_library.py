"""Installation metadata and artwork; text and record data use public ports."""
from dataclasses import asdict
from core.texts import TextRepository
from core.game_library import GameLibrary
from core.game_media import GameMedia
from core.game_details import GameDetails
from renpylens_sdk.storage import StorageClient
from renpylens_sdk.ports import JsonPort
from renpylens_sdk.contracts import ServiceError, call_identity, call_cancelled, call_progress
from renpylens_sdk.services_generated import SERVICES
from core.service_clients.settings import SettingsClient
from core.service_clients.engine_client import EngineClient
from builtin_plugins.domain_snapshot import DomainSnapshots
from core.serialization import public_value as value


def activate(context, host):
    settings = SettingsClient(context)
    repository = TextRepository(settings.values['target_lang'], db_path=host.db_path,
        connection_factory=StorageClient(context.require('storage.database')).connect)
    context.defer(repository.close)
    def game_active():
        session = (getattr(host, 'gameplay', None) or {}).get('session')
        return session is not None and session.state.running
    library = GameLibrary(repository, detector=EngineClient(context).detect,
        source_games=lambda:context.require('store.texts').call('inventory'), game_active=game_active)
    from core.media_sources import MediaSources
    sources = MediaSources(context)
    media = GameMedia(library,settings.values,host.publish or (lambda *_:None), providers=sources)
    context.defer(media.close)
    details = GameDetails(library,media,host.publish or (lambda *_:None),
        records=JsonPort(context.require('store.records'),'records.'),initialize=False)
    media.on_change,media.referenced = details.media_changed,details.media_referenced
    objects = {'library':library,'media':media,'details':details,'metadata':repository}
    if context.runtime is host.registry.runtime:
        host.components.setdefault('data',{}).update({k:v for k,v in objects.items() if k != 'metadata'})
    transfer = DomainSnapshots(repository,'store.library')
    context.defer(transfer.close)
    def changed(payload): details.notify(details.work_for(payload['game_id']),payload['game_id'],change='records')
    context.subscribe('records.changed',changed)
    def invoke(method, params):
        if method.startswith(('export.','import.')): return transfer.call(method,params)
        cancelled = call_cancelled.get()
        def check():
            if cancelled and cancelled.is_set(): raise ServiceError('CANCELLED','Library operation cancelled')
        check()
        params = dict(params)
        if method == 'metadata.list_saved_games':
            import json
            with repository.connection() as connection:
                targets = {identifier:json.loads(raw) if raw else None for identifier,raw in connection.execute('SELECT game_id,target FROM games')} if params.get('with_targets') else {}
            result = []
            for game in library.list(include_version=False):
                target = targets.get(game['game_id'])
                result.append({'game_id':game['game_id'],'title':game['title'],
                    **({'has_target':bool(target),'capabilities':target.get('capabilities') if target else None} if params.get('with_targets') else {})})
            return result
        if method == 'metadata.delete_games':
            with repository.transaction() as connection:
                if params['delete_all']:
                    connection.executemany('DELETE FROM games WHERE game_id=?', [(i,) for i in params['game_ids']])
                else:
                    connection.executemany("INSERT INTO games(game_id,title,library_hidden) VALUES (?,?,1) ON CONFLICT(game_id) DO UPDATE SET library_hidden=1,cover_version='',cover_custom=0", [(i,i) for i in params['game_ids']])
            return None
        if method == 'library.scan':
            progress = call_progress.get()
            params['check'] = check
            if progress is not None:
                params.update(on_directory=lambda path:progress({'directory':path}),
                              on_game=lambda game:progress({'game':game}))
        if method == 'media.submit':
            caller = call_identity.get().plugin_id
            if caller != params['plugin_id'] and not context.runtime.definitions[caller].builtin:
                raise ServiceError('RESOURCE_OWNER','Media origin belongs to another plugin')
            manifest = host.registry.require(host.config,params['plugin_id'])
            params.update(resource_dir=manifest.path,data_dir=host.registry.data_root/manifest.id,check=check)
        namespace,name = method.split('.',1)
        return value(getattr(objects[namespace],name)(**params))
    context.provide('store.library',{method:(lambda p,m=method:invoke(m,p))
                                  for method in SERVICES['store.library']['methods']})
