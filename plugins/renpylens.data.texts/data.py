"""Domain storage plugin: database objects never leave this plugin's boundary."""
import secrets
import threading
from contextlib import contextmanager

from core.texts import TextRepository
from core.serialization import public_value as value
from core.snapshots import TextSnapshot
from renpylens_sdk.storage import StorageClient
from renpylens_sdk.contracts import ServiceError, CallIdentity, call_identity, call_cancelled, call_progress
from renpylens_sdk.services_generated import SERVICES


def activate(context, host):
    from core.service_clients.settings import SettingsClient
    settings = SettingsClient(context)
    from renpylens_sdk.automatic_names import NamesPolicy
    names = NamesPolicy.from_context(context)
    factory = StorageClient(context.require('storage.database')).connect
    repositories, lock = {}, threading.RLock()
    leases = {}
    snapshots = {}
    def revoke(payload):
        identity = CallIdentity(**payload)
        with lock:
            handles = [handle for handle,(owner,_) in repositories.items() if owner == identity]
            entries = [repositories.pop(handle)[1] for handle in handles]
            for handle in handles: leases.pop(handle)
            for handle,(owner,snapshot) in list(snapshots.items()):
                if owner == identity: snapshots.pop(handle); snapshot.close()
        for repository in entries: repository.close()
    context.subscribe('kernel.scope_stopped',revoke)
    primary = TextRepository(settings.values['target_lang'], db_path=host.db_path, connection_factory=factory, names_policy=names)
    context.defer(primary.close)
    from builtin_plugins.domain_snapshot import DomainSnapshots
    transfer = DomainSnapshots(primary, 'store.texts')
    context.defer(transfer.close)

    def open_repository(params):
        owner = call_identity.get()
        parent = params.get('parent')
        with lock:
            if parent:
                entry = repositories.get(parent)
                if entry is None or entry[0] != owner:
                    raise ServiceError('RESOURCE_OWNER', 'Parent repository belongs to another caller')
                lease = leases[parent]
            else:
                lease = [0, threading.RLock()]
        repository = (entry[1] if parent else primary).fork(params['target_lang'])
        handle = secrets.token_urlsafe(24)
        with lock:
            repositories[handle] = (owner, repository)
            leases[handle] = lease
        return {'repository':handle}

    def invalidate_ui(game_ids, target_lang):
        context.emit('translation.texts',{'invalidate_ui':{'game_ids':list(game_ids),'target_lang':target_lang}})

    def index_changed(game_id, target_lang, row, removed=False):
        if row:
            keys = ('id','source','entry_type','speaker','character_id','speaker_translation','translation',
                    'version','is_manual','story_scope','story_key','number_structure','style_spans',
                    'purpose','context_key','disambiguation','ui_name_ref')
            context.emit('translation.index_changed',dict(game_id=game_id,target_lang=target_lang,
                row={key:row[key] for key in keys if key in row},removed=removed))

    def operation(method, params):
        params = dict(params)
        if method == 'open': return open_repository(params)
        if 'repository' in params:
            handle = params.pop('repository')
            with lock:
                entry = repositories.get(handle)
                lease = leases.get(handle)
            if entry is None: raise ServiceError('RESOURCE_EXPIRED', 'Repository has been closed')
            owner, repository = entry
            if owner != call_identity.get(): raise ServiceError('RESOURCE_OWNER', 'Repository belongs to another plugin generation')
            if method == 'close':
                with lock:
                    repositories.pop(handle)
                    leases.pop(handle)
                return repository.close()
            if method == 'texts.invalidate':
                with lease[1]:
                    lease[0] += 1
                    repository.invalidate()
                return None
            if method == 'texts.scope_token':
                with lease[1]: return [*repository.scope_token(), lease[0]]
            if method == 'snapshot.open':
                snapshot = TextSnapshot()
                try: snapshot.extend(repository.iter_scope(params['game_id'], params['target_lang']))
                except Exception:
                    snapshot.close()
                    raise
                snapshot_id = secrets.token_urlsafe(24)
                snapshots[snapshot_id] = (owner, snapshot)
                return {'snapshot':snapshot_id, 'count':len(snapshot)}
            namespace, name = method.split('.', 1)
            target = repository.characters if namespace == 'characters' else repository
            if 'scope' in params:
                params['scope'] = tuple(params['scope'])
                expected_lease = params['scope'][-1]
                params['scope'] = params['scope'][:-1]
            if method == 'texts.iter_scope': return value(list(target.iter_scope(**params)))
        cancelled = call_cancelled.get()
        def check():
            if cancelled and cancelled.is_set(): raise ServiceError('CANCELLED', 'Storage operation cancelled')
        check()
        if method in ('texts.commit_names', 'characters.observe', 'characters.import_static',
                      'characters.apply_machine', 'texts.import_character_profiles'):
            # Captured owner/handle and shared lease are checked in both short
            # storage phases. The native planning call holds none of these locks.
            captured_lease = expected_lease if 'scope' in params else lease[0]
            @contextmanager
            def guard():
                with lease[1], lock:
                    yield (repositories.get(handle) == (owner, repository) and leases.get(handle) is lease
                        and captured_lease == lease[0] and not (cancelled and cancelled.is_set())
                        and (method != 'texts.import_character_profiles'
                             or settings.values.get('auto_collect_names', True)))
            params['guard'] = repository._character_guard(outer=guard) if namespace == 'characters' else guard
            result = getattr(target, name)(**params)
            return None if method == 'texts.import_character_profiles' else value(result)
        if method in ('texts.commit_machine','texts.accept_machine'):
            params['on_progress'] = call_progress.get() if params.pop('notify_accepted',False) else None
            with lease[1]:
                if expected_lease != lease[0]:
                    raise ServiceError('SCOPE_EXPIRED', 'The write scope has changed')
                params['valid'] = lambda:expected_lease == lease[0] and not (cancelled and cancelled.is_set())
                replacing = params.get('replace_machine') or params.get('replace_manual')
                previous = set()
                if replacing:
                    for item in params['items']:
                        identity = item.get('id') or item['source']
                        existing = target.get_entry(identity) or {}
                        if existing.get('translation') or existing.get('is_manual'):
                            previous.add(identity)
                result = value(getattr(target, name)(**params))
            if previous.intersection(result):
                invalidate_ui([repository.game_id],repository.target_lang)
            return result
        if method == 'texts.observe_sources':
            if expected_lease != lease[0]: raise ServiceError('SCOPE_EXPIRED', 'The write scope has changed')
            progress = call_progress.get()
            def checkpoint():
                check()
                if expected_lease != lease[0]: raise ServiceError('SCOPE_EXPIRED', 'The write scope has changed')
                if progress: progress({'checkpoint':True})
            params['check'] = checkpoint
        if method == 'texts.register_interfaces':
            params['valid'] = lambda: expected_lease == lease[0] and not (cancelled and cancelled.is_set())
        if method == 'texts.set_game':
            # Installation metadata belongs to store.library. The filename is
            # needed only for the existing legacy text-identity migration.
            params['register'] = False
        if method in ('texts.render_rows','texts.render_rows_encoded') and params.get('ids') is None:
            local_worker = context.runtime.selected.get('storage.database') == 'renpylens.sqlite'
            return value(target.render_rows(**params,local_worker=local_worker,
                                            encoded=method=='texts.render_rows_encoded'))
        if method in ('texts.delete_game', 'texts.delete_games'):
            params['remove_from_library'] = False
            result = getattr(target, name)(**params)
            if params.get('delete_translations',True) or params.get('delete_manual',True):
                games = params.get('game_ids',[params.get('game_id')])
                context.emit('translation.index_changed',dict(game_ids=games,target_lang=None,
                    machine=params.get('delete_translations',True),manual=params.get('delete_manual',True)))
                invalidate_ui(games,None)
            return result
        removed = (target.lookup(params['game_id'],params['target_lang'],id=params['id'])
                   if method=='texts.delete_entry' else None)
        result = value(getattr(target, name)(**params))
        if method in ('texts.save_edit','texts.delete_entry','texts.set_interface_name','texts.move_to_names'):
            if params['target_lang']:
                index_changed(params['game_id'],params['target_lang'],removed or result,removed=removed is not None)
                invalidate_ui([params['game_id']],params['target_lang'])
        elif method in ('texts.save_manual_translation','texts.clear'):
            if method=='texts.save_manual_translation':
                index_changed(repository.game_id,repository.target_lang,result)
            else:
                context.emit('translation.index_changed',dict(game_ids=[repository.game_id],
                    target_lang=repository.target_lang,machine=True,manual=params.get('include_manual',False)))
            invalidate_ui([repository.game_id],repository.target_lang)
        return result

    for service in ('store.texts',):
        def invoke(method, params):
            if method.startswith(('export.', 'import.')): return transfer.call(method, params)
            if method == 'inventory':
                with primary.connection() as connection:
                    # Seek distinct leading keys instead of visiting every translation.
                    return [row[0] for row in connection.execute("""WITH RECURSIVE
                        texts(id) AS (SELECT MIN(game_id) FROM text_entries UNION ALL
                            SELECT (SELECT MIN(game_id) FROM text_entries WHERE game_id>texts.id) FROM texts WHERE id IS NOT NULL),
                        profiles(id) AS (SELECT MIN(game_id) FROM characters UNION ALL
                            SELECT (SELECT MIN(game_id) FROM characters WHERE game_id>profiles.id) FROM profiles WHERE id IS NOT NULL)
                        SELECT id FROM texts WHERE id IS NOT NULL AND id<>'' UNION
                        SELECT id FROM profiles WHERE id IS NOT NULL AND id<>'' ORDER BY id""")]
            if method in ('snapshot.read', 'snapshot.close'):
                owner, snapshot = snapshots[params['snapshot']]
                if owner != call_identity.get(): raise ServiceError('RESOURCE_OWNER', 'Snapshot belongs to another plugin')
                if method == 'snapshot.read': return value(snapshot.read(params['offset'], params['limit']))
                snapshots.pop(params['snapshot']); snapshot.close(); return None
            return operation(method, params)
        context.provide(service, {method:(lambda params, method=method:invoke(method, params))
                                  for method in SERVICES[service]['methods']})
    def close():
        for _, repository in list(repositories.values()): repository.close()
        repositories.clear(); leases.clear()
        for _, snapshot in snapshots.values(): snapshot.close()
        snapshots.clear()
    return close
