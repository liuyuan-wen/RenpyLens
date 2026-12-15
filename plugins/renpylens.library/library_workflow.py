"""Game-library actions coordinate only selected public services."""
import threading
from .library_actions_service import LibraryService
from core.service_clients.settings import SettingsClient
from renpylens_sdk.runtime_repository import clients
from core.service_clients.engine_client import EngineClient
from core.service_clients.gameplay_client import SessionClient, LiveClient
from core.service_clients.workflow_clients import OverlayClient, WorkbenchClient


def activate(context, host):
    settings = SettingsClient(context)
    data = clients(context,settings.values['target_lang'])
    cache,library,details,media = (data[name] for name in ('cache','library','details','media'))
    context.defer(cache.close)
    def invalidate_versions():
        if context.runtime.selected.get('store.library') == 'renpylens.data.library':
            host.components['data']['library'].invalidate_version_cache()
    workflow = LibraryService(cache=cache,library=library,details=details,media=media,
        session=SessionClient(context),translation=LiveClient(context),workbench=WorkbenchClient(context,cache),
        overlay=OverlayClient(context),publish=host.publish or (lambda *_:None),state_lock=threading.RLock(),
        engines=EngineClient(context),invalidate_versions=invalidate_versions,
        emit_progress=lambda value:context.emit('library.cleanup_progress', value))
    context.defer(workflow.close)
    context.subscribe('session.selected',lambda p:cache.bind_session(p['game_id']))
    settings.changed.connect(lambda fields:cache.set_target_language(settings.values['target_lang']) if 'target_lang' in fields else None)
    context.provide('library',{
        'games.cleanup_status':lambda p:workflow.cleanup_status(p['cleanup_id']),
        'games.list':lambda p:cache.list_saved_games(with_targets=True),'games.library':lambda p:library.list(),
        'games.works':lambda p:details.list(),'games.details':lambda p:details.details(p['work_id'],p.get('game_id',''),refresh_content=p.get('refresh_content',True)),
        'games.statistics':lambda p:details.statistics(p['work_id'],p['game_id']),
        'games.details.update':lambda p:workflow.update_library_details(p['work_id'],p['fields']),
        'games.versions.link':lambda p:details.link(p['work_id'],p['game_ids']),
        'games.versions.unlink':lambda p:details.unlink(p['game_id']),
        'games.versions.update':lambda p:details.version_update(p['game_id'],p['label']),
        'games.playtime':lambda p:details.playtime(p['work_id'],p.get('game_id',''),offset=p.get('offset',0),limit=p.get('limit',50)),
        'games.works.media':lambda p:details.media_list(p['work_id'],p['game_id']),
        'games.works.delete':lambda p:workflow.delete_library_work(p['work_id'],delete_translations=p['delete_translations'],
            delete_manual=p['delete_manual'],delete_characters=p.get('delete_characters',True),
            uninstall=p['uninstall_hook'],remove_from_library=p['remove_from_library'],cleanup_id=p.get('cleanup_id','')),
        'games.add':lambda p:workflow.add_library_games(p['paths']),
        'games.scan_start':lambda p:workflow.start_library_scan(p['paths']),
        'games.scan_status':lambda p:workflow.library_scan_status(p['scan_id']),
        'games.scan_cancel':lambda p:workflow.library_scan_status(p['scan_id'],cancel=True),
        'games.activate':lambda p:workflow.activate_library_game(p['game_id']),
        'games.launch':lambda p:workflow.launch_library_game(p['game_id']),
        'games.cover':lambda p:library.cover(p['game_id'],p.get('width',0),p.get('height',0)),
        'games.set_cover':lambda p:workflow.set_library_cover(p['game_id'],p['path']),
        'games.media.providers':lambda p:media.providers_list(),
        'games.media.list':lambda p:media.list(p['game_id']),
        'games.media.reorder':lambda p:media.reorder(p['game_ids']),
        'games.media.refresh':lambda p:media.refresh(p['game_id'],provider=p.get('provider',''),force=p.get('force',True),automatic=p.get('automatic',False)),
        'games.media.search':lambda p:media.search(p['game_id'],p['provider'],p['query']),
        'games.media.bind':lambda p:media.bind(p['game_id'],p['provider'],p['external_id']),
        'games.media.image':lambda p:media.image(p['game_id'],p.get('candidate_id',''),thumbnail=p.get('thumbnail',False)),
        'games.media.select':lambda p:workflow.select_library_media(p['game_id'],p['candidate_id']),
        'games.media.delete':lambda p:details.remove_media(p['game_id'],p['candidate_id']),
        'games.rename':lambda p:workflow.rename_library_game(p['game_id'],p['title']),
        'games.directory':lambda p:library.directory(p['game_id']),
        'games.delete':lambda p:workflow.delete_game(p['game_id'],delete_translations=p['delete_translations'],
            delete_manual=p['delete_manual'],delete_characters=p.get('delete_characters',True),
            uninstall=p['uninstall_hook'],remove_from_library=p['remove_from_library'],cleanup_id=p.get('cleanup_id','')),
        'games.delete_all':lambda p:workflow.delete_all_games(delete_translations=p['delete_translations'],delete_manual=p['delete_manual'],
            delete_characters=p.get('delete_characters',True),uninstall=p['uninstall_hook'],remove_from_library=p['remove_from_library'],
            cleanup_id=p.get('cleanup_id',''))})
    host.components['library_actions'] = workflow
