"""Python workflow ports for the domain storage contracts."""
import os
from renpylens_sdk.ports import JsonPort
from renpylens_sdk.contracts import ServiceError, EditConflictError


class RepositoryClient(JsonPort):
    def __init__(self, service, target_lang, *, parent=None, library=None):
        handle = service.call('open', {'target_lang':target_lang, **({'parent':parent} if parent else {})})['repository']
        super().__init__(service, 'texts.', {'repository':handle})
        self.characters = JsonPort(service, 'characters.', self.bound)
        self._game_id, self._target_lang = '', target_lang
        self.closed = False
        self.library = library

    @property
    def game_id(self): return self._game_id
    @property
    def target_lang(self): return self._target_lang

    def set_game(self, game_exe, *, register=True, **kwargs):
        if register and game_exe and self.library:
            self.register_game(game_exe, kwargs.get('game_id') or os.path.basename(game_exe),
                kwargs.get('game_title',''),kwargs.get('game_target'),kwargs.get('launch_path',''))
        self.service.call('texts.set_game', {**self.bound, 'game_exe':game_exe, **kwargs})
        self._game_id = self.scope_token()[0]

    def set_target_language(self, target_lang):
        self.service.call('texts.set_target_language', {**self.bound, 'target_lang':target_lang})
        self._target_lang = target_lang

    def fork(self, target_lang):
        return type(self)(self.service, target_lang, parent=self.bound['repository'], library=self.library)
    def register_game(self, game_exe, game_id, game_title='', game_target=None, launch_path=''):
        return self.library.call('metadata.register_game',{'game_exe':game_exe,'game_id':game_id,'game_title':game_title,
            'game_target':game_target,'launch_path':launch_path})
    def list_saved_games(self, with_targets=False):
        return self.library.call('metadata.list_saved_games',{'with_targets':with_targets})
    def get_game_target(self, game_id): return self.library.call('metadata.get_game_target',{'game_id':game_id})
    def get_game_title(self, game_id): return self.library.call('metadata.get_game_title',{'game_id':game_id})
    def delete_game(self, game_id, **options): return self.delete_games([game_id],**options)
    def delete_games(self, game_ids, **options):
        result = self.service.call('texts.delete_games',{**self.bound,'game_ids':game_ids,**options})
        if options.get('remove_from_library',True):
            self.library.call('metadata.delete_games',{'game_ids':game_ids,
                'delete_all':all(options.get(key, True) for key in
                    ('delete_translations', 'delete_manual', 'delete_characters'))})
        return result
    def invalidate(self): return self.service.call('texts.invalidate', self.bound)
    def scope_token(self): return tuple(self.service.call('texts.scope_token', self.bound))

    def close(self):
        if self.closed: return
        self.closed = True
        try: self.service.call('close', self.bound)
        except ServiceError as error:
            if error.code not in {'PLUGIN_STOPPED','SERVICE_UNAVAILABLE','RESOURCE_EXPIRED'}: raise

    def iter_scope(self, game_id, target_lang):
        snapshot = self.service.call('snapshot.open', {**self.bound, 'game_id':game_id,'target_lang':target_lang})
        try:
            for offset in range(0, snapshot['count'], 500):
                yield from self.service.call('snapshot.read', {'snapshot':snapshot['snapshot'],'offset':offset,'limit':500})
        finally:
            self.service.call('snapshot.close', {'snapshot':snapshot['snapshot']})

    def __enter__(self): return self
    def __exit__(self, *_): self.close()

    def iter_entries(self, *, batch_size=500):
        if not 1 <= batch_size <= 2000: raise ValueError('batch_size must be between 1 and 2000')
        snapshot = self.service.call('snapshot.open', {**self.bound, 'game_id':self.game_id,'target_lang':self.target_lang})
        try:
            for offset in range(0, snapshot['count'], batch_size):
                rows = self.service.call('snapshot.read', {'snapshot':snapshot['snapshot'],'offset':offset,'limit':batch_size})
                profiles = self.translation_context(self.game_id, rows)
                from . import entry_id
                yield [{**row, 'character':profile} for row,profile in zip(rows,profiles)]
        finally: self.service.call('snapshot.close', {'snapshot':snapshot['snapshot']})

    def apply(self, results, *, mode='fill_missing', expected_versions=None):
        from . import to_dict, entry_id
        from .results import apply_results
        scope = self.scope_token()
        versions = {} if expected_versions is not None else None
        def lookup(result):
            source=result.get('source','')
            if not result.get('id'): return None
            row=self.get_entry(result['id'])
            if row and source and source!=row['source']:return None
            if row and expected_versions is not None:
                expected = expected_versions.get(row['id'])
                if expected is None and row['source'] in expected_versions:
                    unique = self.get_entry(row['source'])
                    if unique and unique['id'] == row['id']:
                        expected = expected_versions[row['source']]
                if expected is not None:
                    if row['version'] != str(expected):
                        raise EditConflictError('This entry has changed; reload before saving')
                    versions[row['id']] = expected
            return {**row,'id':result['id']} if row else None
        return apply_results([to_dict(result) for result in results],lookup=lookup, mode=mode,
            commit=lambda rows,replace:self.commit_machine(rows,scope=scope,replace_machine=replace,
                expected_versions=versions,strict_versions=expected_versions is not None))

    def commit_machine(self, items, *, scope, valid=lambda:True, on_progress=None, **kwargs):
        if not valid(): raise EditConflictError('The text scope has changed')
        if on_progress is not None:
            kwargs['notify_accepted'] = True
        return set(self.service.call('texts.commit_machine', {**self.bound,'items':items,'scope':list(scope),**kwargs},
                                     on_progress=on_progress))

    def accept_machine(self, items, *, scope, valid=lambda:True, on_progress=None, **kwargs):
        if not valid(): raise EditConflictError('The text scope has changed')
        if on_progress is not None:kwargs['notify_accepted']=True
        return set(self.service.call('texts.accept_machine', {**self.bound,'items':items,'scope':list(scope),**kwargs},
                                     on_progress=on_progress))

    def observe_sources(self, items, *, scope, check=None, **kwargs):
        if check is not None:
            check()
        return self.service.call('texts.observe_sources', {**self.bound,'items':items,'scope':list(scope),**kwargs},
                                 on_progress=(lambda _:check()) if check is not None else None)


class PlaytimeClient(JsonPort):
    def __init__(self, service):
        super().__init__(service, 'playtime.')
        self.running = lambda:False
    def start(self, game_id, version, running):
        self.running = running
        return self.service.call('playtime.start', {'game_id':game_id,'version':version})
    def tick(self):
        return self.service.call('playtime.tick' if self.running() else 'playtime.stop', {})

    def stop(self, *, account=True):
        result = self.service.call('playtime.stop', {'account':account})
        self.running = lambda:False
        return result


class LibraryClient(JsonPort):
    def __init__(self, service): super().__init__(service, 'library.')
    def scan(self, paths, *, check=lambda:None, on_directory=lambda _:None, on_game=lambda _:None):
        check()
        def progress(event):
            check()
            if 'directory' in event: on_directory(event['directory'])
            if 'game' in event: on_game(event['game'])
        return self.service.call('library.scan', {'paths':paths}, on_progress=progress)


class MediaClient(JsonPort):
    def __init__(self, service): super().__init__(service, 'media.')
    def submit(self, game_id, plugin_id, candidates, *, resource_dir, data_dir, check):
        check()
        return self.service.call('media.submit', {'game_id':game_id,'plugin_id':plugin_id,'candidates':candidates,
                                                })
    def close(self): pass  # The provider owns media jobs; workflow disposal cannot stop another provider.


def clients(context, target_lang, repository_class=RepositoryClient):
    texts, library, records = (context.require(name) for name in ('store.texts','store.library','store.records'))
    return {'cache':repository_class(texts, target_lang,library=library), 'library':LibraryClient(library),
            'media':MediaClient(library), 'details':JsonPort(library, 'details.'),
            'playtime':PlaytimeClient(records), 'reading_progress':JsonPort(records, 'reading.')}
