"""Coordinate game library operations with the active session and text scope."""
from dataclasses import asdict, replace
from core import logging as journal
from core.locking import state_operation
from core.tasks import TaskService
from engine_adapters import detect_game


class LibraryService:
    def __init__(self, *, cache, library, details, media, session, translation,
                 workbench, overlay, publish, state_lock, engines=None):
        self.detect_game = engines.detect if engines else detect_game
        self.cache, self.library, self.details, self.media = cache, library, details, media
        self.session, self.translation, self.workbench = session, translation, workbench
        self.overlay, self.publish, self.state_lock = overlay, publish, state_lock
        self.library_scan = TaskService(lambda *_: None)

    def close(self):
        self.library_scan.close()

    @state_operation
    @journal.operation('library', 'library.imported')
    def add_library_games(self, paths):
        result = self.library.add(paths)
        added = self.details.sync(game_ids=result['added'])
        self.publish("games", self.cache.list_saved_games(with_targets=True))
        # Start with the default recent order; the view supplies exact locale
        # collation and any later sorting/filter changes for the pending queue.
        for game in sorted(added, key=lambda g: (-g['last_launched_at'], -g['added_at'], g['title'].casefold())):
            self.media.refresh(game['game_id'], force=False, automatic=True, priority=False)
        return result

    def start_library_scan(self, paths):
        def scan(task):
            def directory(path):
                task.progress(task.state["progress"] + 1, message=path)
            result = self.library.scan(paths, check=task.check, on_directory=directory,
                                       on_game=lambda game: task.state["games"].append(game))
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

    def delete_library_work(self, work_id, **options):
        versions = self.details.versions(work_id)
        ids = [v['game_id'] for v in versions]
        self.delete_games(ids, **options)
        if options.get('remove_from_library', True):
            self.details.delete(work_id)
            for game_id in ids:
                self.media.forget(game_id)
                self.library.forget_cover(game_id)
        return {'deleted': True}

    def delete_game(self, game_id, *, delete_translations=True, delete_manual=True, delete_characters=True, uninstall=True,
                    remove_from_library=True):
        self.delete_games([game_id], delete_translations=delete_translations,
                          delete_manual=delete_manual, delete_characters=delete_characters,
                          uninstall=uninstall, remove_from_library=remove_from_library)

    @state_operation
    def delete_all_games(self, *, delete_translations=True, delete_manual=True, delete_characters=True, uninstall=True,
                         remove_from_library=True):
        self.delete_games([game["game_id"] for game in self.library.list()],
                          delete_translations=delete_translations, delete_manual=delete_manual,
                          delete_characters=delete_characters, uninstall=uninstall,
                          remove_from_library=remove_from_library)

    @state_operation
    @journal.operation('workbench', 'games.cleaned')
    def delete_games(self, game_ids, *, delete_translations=True, delete_manual=True, delete_characters=True, uninstall=True,
                     remove_from_library=True):
        if not game_ids or not any((delete_translations, delete_manual, delete_characters, uninstall, remove_from_library)):
            return
        targets = []
        if uninstall:
            for game_id in game_ids:
                saved = self.cache.get_game_target(game_id)
                target = self.detect_game(saved["exe_path"]) if saved else None
                if target:
                    targets.append(target)
            # Check every version before detaching or changing any installation.
            for target in targets:
                self.session.check_uninstall_target(target)
        active = self.session.state.target
        active_affected = bool(active and active.cache_id in game_ids)
        if active_affected and (uninstall or remove_from_library):
            # Retire the transport before removing its hook or library entry.
            self.session.disconnect_game(keep_selected=not remove_from_library)
        if uninstall:
            for target in targets:
                ok, message = self.session.uninstall_target(target)
                if not ok:
                    raise RuntimeError(message)
        self.workbench.invalidate_scope()
        if active_affected and not (uninstall or remove_from_library):
            # Discard old translation requests without resetting the live hook
            # connection or allowing earlier dialogue events to replay.
            self.translation.reset_branch_prefetch(discard_results=True, reset_event_order=False)
            self.translation.text_generation += 1
        if remove_from_library:
            self.details.removed(game_ids)
        self.cache.delete_games(game_ids, delete_translations=delete_translations, delete_manual=delete_manual,
                                delete_characters=delete_characters,
                                remove_from_library=remove_from_library)
        if active_affected and not (uninstall or remove_from_library):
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
            if self.workbench.selected_game in game_ids:
                self.workbench.selected_game = ""
        if uninstall:
            active = self.session.state.target
            if active and active.cache_id in game_ids:
                self.session.state.installed = False
        self.workbench.refresh()
        self.publish("games",self.cache.list_saved_games(with_targets=True))
