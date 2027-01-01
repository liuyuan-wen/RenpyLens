"""Coordinate game library operations with the active session and text scope."""
from dataclasses import asdict, replace
from collections import OrderedDict
from functools import wraps
import os
from threading import RLock
import time
import uuid
from core import logging as journal
from core.game_library import _discover_library_games
from core.locking import state_operation
from core.tasks import TaskService
from engine_adapters import detect_game
from renpylens_sdk.contracts import ServiceError, call_progress, check_cancelled


def cleanup_request(method):
    """Own the complete public operation, including lock wait and work tails."""
    @wraps(method)
    def run(self, *args, **options):
        cleanup_id = options.pop('cleanup_id', '') or uuid.uuid4().hex
        with self._cleanup_lock:
            if cleanup_id in self._cleanups:
                raise ServiceError('CLEANUP_ID_REUSED', 'This cleanup request already exists')
            self._cleanups[cleanup_id] = dict(cleanup_id=cleanup_id, seq=0,
                state='running', phase='waiting', current=0, total=0, completed=0, uninstalled=0)
        started = time.perf_counter_ns()
        operation_id = journal.context_fields().get('operation_id') or uuid.uuid4().hex
        acquired = False
        with journal.scope(cleanup_id=cleanup_id, operation_id=operation_id):
            self._progress(phase='waiting')
            journal.emit('library', 'games.cleanup_started', command=method.__name__,
                **{k:v for k,v in options.items() if k in ('delete_translations','delete_manual',
                    'delete_characters','uninstall','remove_from_library')})
            try:
                with journal.cleanup_stage('library_write_lock_wait'):
                    while not self._library_writes.acquire(timeout=.05):
                        check_cancelled()
                    acquired = True
                check_cancelled()
                result = method(self, *args, **options)
                state = self.cleanup_status(cleanup_id)
                self._progress(state='done', phase='finishing', completed=state['total'])
                journal.emit('workbench', 'games.cleaned', count=state['total'],
                    duration_ms=round((time.perf_counter_ns()-started)/1e6, 3))
                return result
            except Exception as error:
                error._journal_cleanup_error = True
                phase = self.cleanup_status(cleanup_id)['phase']
                code = getattr(error, 'code', type(error).__name__)
                self._progress(state='failed', failed_phase=phase, error_code=code)
                journal.emit('library', 'games.cleanup_failed', level='ERROR', phase=phase,
                    error_code=code, duration_ms=round((time.perf_counter_ns()-started)/1e6,3))
                raise
            finally:
                if acquired:
                    self._library_writes.release()
    return run


class LibraryService:
    def __init__(self, *, cache, library, details, media, session, translation,
                 workbench, overlay, publish, state_lock, engines=None, invalidate_versions=lambda: None,
                 emit_progress=lambda value: None):
        self.detect_game = engines.detect if engines else detect_game
        self.cache, self.library, self.details, self.media = cache, library, details, media
        self.session, self.translation, self.workbench = session, translation, workbench
        self.overlay, self.publish, self.state_lock = overlay, publish, state_lock
        self._library_writes = RLock()
        self._cleanup_lock = RLock()
        self._cleanups = OrderedDict()
        self._emit_progress = emit_progress
        self._import_generation = 0
        self._invalidate_versions = invalidate_versions
        self.library_scan = TaskService()

    def cleanup_status(self, cleanup_id):
        with self._cleanup_lock:
            state = self._cleanups.get(cleanup_id)
            return dict(state) if state is not None else None

    def _progress(self, **fields):
        cleanup_id = journal.context_fields().get('cleanup_id')
        if not cleanup_id:
            return
        with self._cleanup_lock:
            state = self._cleanups[cleanup_id]
            state.update(fields)
            state['seq'] += 1
            value = dict(state)
            if state['state'] != 'running':
                self._cleanups.move_to_end(cleanup_id)
            terminal = [key for key, item in self._cleanups.items() if item['state'] != 'running']
            for key in terminal[:-32]:
                del self._cleanups[key]
        try:
            self.publish('games.cleanup_progress', value)
            self._emit_progress(value)
        except (OSError, ServiceError) as error:
            # Observer loss must not interrupt a file/database transaction.
            journal.emit('library', 'games.cleanup_publish_failed', level='WARNING',
                         error_code=getattr(error, 'code', type(error).__name__))

    def close(self):
        self.library_scan.close()

    @journal.operation('library', 'library.imported')
    def add_library_games(self, paths):
        with self.state_lock:
            generation = self._import_generation
        errors = []
        prepared = [(target.exe_path, target.cache_id, target.title, asdict(target), launch_path)
                    for target, launch_path in _discover_library_games(
                        paths, errors, check=check_cancelled, detector=self.detect_game)]
        added_ids = []
        # Serialize catalog writes and reconciliation with removal. A game
        # can launch while discovery or work metadata reconciliation is busy.
        with self._library_writes:
            known = {row['game_id'] for row in self.cache.list_saved_games()}
            for row in prepared:
                with self.state_lock:
                    check_cancelled()
                    if generation != self._import_generation:
                        raise ServiceError('LIBRARY_CHANGED', 'The library changed during import')
                    self.cache.register_game(*row)
                if row[1] not in known:
                    known.add(row[1])
                    added_ids.append(row[1])
            self._invalidate_versions()
            added = self.details.sync(game_ids=added_ids)
            games = self.cache.list_saved_games(with_targets=True)
            with self.state_lock:
                self.publish("games", games)
        # Artwork is optional after the import commits. The media queue skips
        # games removed since publication and accepts the rest in recent order.
        for game in sorted(added, key=lambda g: (-g['last_launched_at'], -g['added_at'], g['title'].casefold())):
            self.media.refresh(game['game_id'], force=False, automatic=True, priority=False)
        return {'added':added_ids, 'errors':errors}

    def start_library_scan(self, paths):
        def scan(task):
            def directory(path):
                task.progress(task.state["progress"] + 1, message=path)
            result = self.library.scan(paths, check=task.check, on_directory=directory,
                                       on_game=task.append_scan_game)
            task.state["errors"] = result["errors"]
            return {"found": len(result["games"])}
        return self.library_scan.start("library_scan", {}, scan, games=[], errors=[])

    def library_scan_status(self, scan_id, *, cancel=False):
        return self.library_scan.inspect(scan_id, cancel=cancel)

    @state_operation
    def activate_library_game(self, game_id):
        game = self.session.state.target
        if game and game.cache_id == game_id:
            return asdict(game)
        return self.session.select_game(self.library.launch_path(game_id))

    @state_operation
    def launch_library_game(self, game_id):
        self.activate_library_game(game_id)
        return self.session.start_game()

    def set_library_cover(self, game_id, path):
        # Image discovery/decoding uses the library's per-game lock and must
        # not hold up game sessions or settings behind the application lock.
        if path:
            result = self.library.set_cover(game_id, path)
            self.media.import_current(game_id, manual=True)
            self.media.notify_changed(game_id)
        else:
            result = self.media.restore(game_id)
        self.details.pin_cover(game_id, self.media.state(game_id).get('selected_id', '') if path else '')
        self.publish("games", self.cache.list_saved_games(with_targets=True))
        return result

    @state_operation
    @journal.operation('library', 'library.renamed')
    def rename_library_game(self, game_id, title):
        result = self.library.rename(game_id, title)
        self.details.sync(game_ids=[game_id])
        self.update_library_details(self.details.work_for(game_id), {'title': result['title']})
        if self.session.state.target and self.session.state.target.cache_id == game_id:
            self.session.state.target = replace(self.session.state.target, title=result["title"])
            self.publish("game", asdict(self.session.state.target))
        self.publish("games", self.cache.list_saved_games(with_targets=True))
        return result

    def update_library_details(self, work_id, fields):
        result = self.details.update(work_id, fields)
        if 'title' in fields and self.session.state.target and self.details.work_for(self.session.state.target.cache_id) == work_id:
            self.session.state.target = replace(self.session.state.target, title=fields['title'].strip())
            self.publish('game', asdict(self.session.state.target))
        return result

    def select_library_media(self, game_id, candidate_id):
        result = self.media.select(game_id, candidate_id)
        self.details.pin_cover(game_id, candidate_id)
        return result

    @cleanup_request
    def delete_library_work(self, work_id, *, cleanup_id='', **options):
        with journal.cleanup_stage('versions_resolve'):
            versions = self.details.versions(work_id)
            ids = [v['game_id'] for v in versions]
        self.delete_games(ids, **options)
        if options.get('remove_from_library', True):
            self._progress(phase='finishing')
            with journal.cleanup_stage('work_metadata'):
                self.details.delete(work_id)
            with journal.cleanup_stage('media_cleanup'):
                for game_id in ids:
                    self.media.forget(game_id)
                    self.library.forget_cover(game_id)
        return {'deleted': True}

    @cleanup_request
    def delete_game(self, game_id, *, delete_translations=True, delete_manual=True, delete_characters=True, uninstall=True,
                    remove_from_library=True, cleanup_id=''):
        self.delete_games([game_id], delete_translations=delete_translations,
                          delete_manual=delete_manual, delete_characters=delete_characters,
                          uninstall=uninstall, remove_from_library=remove_from_library)

    @cleanup_request
    def delete_all_games(self, *, delete_translations=True, delete_manual=True, delete_characters=True, uninstall=True,
                         remove_from_library=True, cleanup_id=''):
        with journal.cleanup_stage('versions_resolve'):
            ids = [game['game_id'] for game in self.library.list()]
        self.delete_games(ids, delete_translations=delete_translations, delete_manual=delete_manual,
                          delete_characters=delete_characters, uninstall=uninstall,
                          remove_from_library=remove_from_library)

    def delete_games(self, game_ids, **options):
        with self._library_writes:
            with journal.cleanup_stage('state_lock_wait'):
                self.state_lock.acquire()
            try:
                return self._delete_games(game_ids, **options)
            finally:
                self.state_lock.release()

    def _delete_games(self, game_ids, *, delete_translations=True, delete_manual=True, delete_characters=True, uninstall=True,
                     remove_from_library=True):
        self._progress(phase='preparing', total=len(game_ids))
        if not game_ids or not any((delete_translations, delete_manual, delete_characters, uninstall, remove_from_library)):
            return
        targets = []
        if uninstall:
            for game_id in game_ids:
                with journal.cleanup_stage('saved_target_read', game_id=game_id):
                    saved = self.cache.get_game_target(game_id)
                with journal.cleanup_stage('detect_game', game_id=game_id):
                    target = self.detect_game(saved["exe_path"]) if saved else None
                if target:
                    targets.append(target)
            # Check every version before detaching or changing any installation.
            with journal.cleanup_stage('preflight'):
                batch = getattr(self.session, 'check_uninstall_targets', None)
                if batch is not None:
                    batch(targets)
                else:
                    for target in targets:
                        self.session.check_uninstall_target(target)
        active = self.session.state.target
        active_affected = bool(active and active.cache_id in game_ids)
        if active_affected and (uninstall or remove_from_library):
            # Retire the transport before removing its hook or library entry.
            self._progress(phase='disconnecting')
            with journal.cleanup_stage('disconnect'):
                self.session.disconnect_game(keep_selected=not remove_from_library)
        if uninstall:
            removed = set()
            for index, target in enumerate(targets, 1):
                self._progress(phase='uninstalling', current=index, game_id=target.cache_id)
                identity = (target.engine, os.path.normcase(target.content_dir),
                            target.cache_id if target.bundle_path else '')
                if identity in removed:
                    continue
                with journal.cleanup_stage('uninstall', game_id=target.cache_id):
                    ok, message = self.session.uninstall_target(target)
                if not ok:
                    raise RuntimeError(message)
                removed.add(identity)
                self._progress(uninstalled=len(removed))
        with journal.cleanup_stage('scope_invalidate'):
            self.workbench.invalidate_scope()
        if active_affected and not (uninstall or remove_from_library):
            # Discard old translation requests without resetting the live hook
            # connection or allowing earlier dialogue events to replay.
            with journal.cleanup_stage('prefetch_reset'):
                self.translation.reset_branch_prefetch(discard_results=True, reset_event_order=False)
            self.translation.text_generation += 1
        if remove_from_library:
            with journal.cleanup_stage('library_metadata'):
                self.details.removed(game_ids)
            # Text storage emits a refresh during deletion. Retire a separate
            # workbench selection before that first notification.
            if self.workbench.selected_game in game_ids:
                self.workbench.selected_game = ""
        def version_started(event):
            position = event['current']
            self._progress(current=position, game_id=game_ids[position - 1])

        self._progress(phase='deleting', current=1, game_id=game_ids[0])
        with journal.cleanup_stage('database'):
            token = call_progress.set(version_started)
            try:
                self.cache.delete_games(game_ids, delete_translations=delete_translations, delete_manual=delete_manual,
                                        delete_characters=delete_characters,
                                        remove_from_library=remove_from_library)
            finally:
                call_progress.reset(token)
        self._progress(phase='finishing', data_cleared=bool(delete_translations or delete_manual or delete_characters))
        if remove_from_library:
            self._import_generation += 1
        if active_affected and not (uninstall or remove_from_library):
            if getattr(self.session.state, 'running', False) or getattr(self.session.state, 'restored_running', False):
                self.translation.resume_current_page()
            else:
                self.translation.refresh_current_display_from_cache()
        self.workbench.translation_failures.clear(game_ids=game_ids)
        if remove_from_library:
            for game_id in game_ids:
                try:
                    self.media.forget(game_id)
                    if not self.details.media_referenced(game_id):
                        self.library.forget_cover(game_id)
                except OSError as exc:
                    journal.emit("storage", "cover.cleanup_failed", level="WARNING", game_id=game_id, error_code=type(exc).__name__)
        if uninstall:
            active = self.session.state.target
            if active and active.cache_id in game_ids:
                self.session.state.installed = False
        with journal.cleanup_stage('workbench_refresh'):
            self.workbench.refresh()
        with journal.cleanup_stage('list_games'):
            games = self.cache.list_saved_games(with_targets=True)
        with journal.cleanup_stage('publish'):
            self.publish('games', games)
