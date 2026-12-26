"""Own workbench scope, scans, edits, previews and scoped translation tasks."""
from contextlib import closing, contextmanager
from copy import deepcopy
import secrets
import threading
import sqlite3
import time
import uuid
from core import logging as journal
from core.locking import state_operation
from core.snapshots import TextSnapshot
from core.tasks import TaskCancelled
from core.texts import BatchConflictError, TextRepository, machine_conflict
from core.bulk_translation import BulkTranslation
from core.interface_names import usable_name_text
from engine_adapters import detect_game, engine_adapter
from i18n import tr
from plugin_manager import PluginRegistry
from plugin_host import HostServices
from request_policy import RequestOptions
from renpylens_sdk.translation_types import BatchRequest
from renpylens_sdk.translation_quality import validate_translation
from translation_stream import ProgressThrottle, visible_stream_text
from translator import create_translator
from renpylens_sdk import entry_id
from renpylens_sdk.contracts import ServiceError, call_cancelled
from renpylens_sdk.runtime_repository import RuntimeRepositoryClient


class WorkbenchService:
    def __init__(self, *, config, cache, library, translation, session, tasks, failures,
                 media, publish, host_call, state_lock, db_path, plugin_registry=None, engines=None, drafts=None):
        self.detect_game = engines.detect if engines else detect_game
        self.engine_adapter = engines.adapter if engines else engine_adapter
        self.plugin_registry = plugin_registry or PluginRegistry()
        self.config, self.cache, self.translation = config, cache, translation
        self.library = library
        self.session, self.tasks, self.translation_failures = session, tasks, failures
        self.media, self.publish = media, publish
        self.host_call, self.state_lock, self._db_path = host_call, state_lock, db_path
        self.selected_game = ''
        self._scope_generation = 0
        self._scan = None
        self._previews = {}
        self.drafts = drafts
        self._agent_scopes = {}
        self._agent_entries = {}
        self._agent_previews = {}
        self._requests = set()
        self._command_contexts = {}
        self._task_start_lock = threading.Lock()
        self._closing = False

    def on_game_exit(self):
        with self.state_lock:
            if self._scan:
                self._scan['error'] = str(tr('bulk.game_exited'))
                self._scan['done'].set()

    def on_message(self, message):
        with self.state_lock:
            scan = self._scan
            if not scan or scan['done'].is_set() or message.get('job_id') != scan['job_id'] or scan['task'].cancelled.is_set():
                return
            kind = message.get('type')
            if kind == 'bulk_scan_chunk':
                scan['snapshot'].extend(message.get('items', []))
                characters = scan['characters']
                if characters is not None:
                    for profile in message.get('characters', []):
                        identity, name = profile.get('character_id'), profile.get('who')
                        if isinstance(identity, str) and isinstance(name, str) and usable_name_text(identity) and usable_name_text(name):
                            characters[identity] = name
                try:
                    scan['task'].progress(len(scan['snapshot']), message=str(tr('workbench.scanning')))
                except TaskCancelled:
                    return
            elif kind in ('bulk_scan_finished', 'bulk_scan_error', 'bulk_scan_cancelled'):
                scan['error'] = message.get('message', '') if kind == 'bulk_scan_error' else ''
                scan['cancelled'] = kind == 'bulk_scan_cancelled'
                scan['done'].set()

    def close(self):
        self._closing = True
        self.clear_agent_state()
        self.cancel_requests()
        self.tasks.cancel(reason='shutdown')
        for preview in self._previews.values(): preview['snapshot'].close()
        self._previews.clear()

    @contextmanager
    def request(self):
        """Bind an interactive operation to its scope and provider generation."""
        with self.state_lock:
            if self._closing:
                raise TaskCancelled()
            scope, generation = self.scope(), self.translation.text_generation
            cancelled = threading.Event()
            self._requests.add(cancelled)
        def valid():
            return (not cancelled.is_set() and not self._closing and self.scope() == scope
                    and generation == self.translation.text_generation)
        try:
            yield cancelled, valid
        finally:
            with self.state_lock:
                self._requests.discard(cancelled)

    def cancel_requests(self):
        with self.state_lock:
            for cancelled in self._requests:
                cancelled.set()

    @state_operation
    def bind_session(self, game_id):
        # A separately selected historical game survives an unrelated detach.
        previous = self.cache.game_id
        self.cache.bind_session(game_id)
        if game_id or self.selected_game == previous:
            self.selected_game = game_id

    def scope(self):
        return {"game_id":self.selected_game or self.cache.game_id, "target_lang":self.config["target_lang"],
                "generation":self._scope_generation}

    @state_operation
    def invalidate_scope(self):
        self.cache.invalidate()
        self.tasks.cancel(reason="scope_changed")
        self.cancel_requests()
        self._scope_generation += 1
        previews, self._previews = self._previews, {}
        for preview in previews.values():
            preview["snapshot"].close()

    def refresh(self, *args, **kwargs):
        scope = self.scope()
        self.publish("texts", scope)
        self.publish("characters", {"game_id":scope["game_id"]})

    def repository(self, scope, *, atomic=False):
        if atomic and isinstance(self.cache, RuntimeRepositoryClient):
            # require_all and structured batch errors are host-private. Use the
            # same database and per-game locks without extending the SDK port.
            repository = TextRepository(scope['target_lang'], db_path=self._db_path, _schema_ready=True)
            repository.name_policy = self.cache.name_policy
        else:
            repository = self.cache.fork(scope["target_lang"])
        try:
            repository.set_game("", game_id=scope["game_id"])
            return repository
        except BaseException:
            repository.close()
            raise

    def _scan_target(self, game_id):
        target = self.session.state.target
        if target is None or target.cache_id != game_id:
            saved = self.cache.get_game_target(game_id)
            target = self.detect_game(saved["exe_path"]) if saved else None
        return target

    def scan(self, task, repository):
        task.stage("scan")
        task.check()
        target = self._scan_target(repository.game_id)
        if target is None:
            raise ValueError("This game has no available scan target")
        if not (target.capabilities.offline_scan or target.capabilities.runtime_scan):
            raise ValueError(str(tr("bulk.scan_unavailable")))
        snapshot = task.retain(TextSnapshot())
        adapter = self.engine_adapter(target.engine)
        scan_scope = task.state["scope"]
        characters = None
        if adapter.scan:
            adapter.scan(target, snapshot.extend, task.check, task.cancelled.is_set,
                         lambda done, total, name: task.progress(done, total, message=name))
        else:
            if target != self.session.state.target:
                raise ValueError(str(tr('bulk.select_game_before_scan')))
            if target.engine == 'godot' and self.config.get('auto_collect_names', True):
                characters = {}
                character_revision = repository.game_revision(repository.game_id)
            if not self.translation.hook_session_ready:
                task.progress(0, message=str(tr("bulk.starting_game")))
                self.session.start_game()
                deadline = time.monotonic() + 20
                while not self.translation.hook_ready_event.wait(.1):
                    task.check()
                    if time.monotonic() >= deadline:
                        raise TimeoutError(str(tr("bulk.hook_timeout")))
            deadline = time.monotonic() + 45
            while not self.translation.hook_runtime_ready_event.wait(.1):
                task.check()
                if time.monotonic() >= deadline:
                    raise TimeoutError(str(tr("bulk.runtime_timeout")))
            scan = {"job_id": task.state["id"], "snapshot": snapshot, "characters": characters,
                    "done": threading.Event(), "error": "", "task": task}
            with self.state_lock:
                if self._scan:raise ValueError('A runtime scan is already running')
                self._scan = scan
            try:
                task.check()
                request = {"job_id": scan["job_id"]}
                if characters is not None:
                    request["collect_characters"] = True
                ok, error = self.translation.send_hook_control_command("scan_all", request)
                if not ok:
                    raise RuntimeError(error)
                while not scan["done"].wait(.1):
                    if task.cancelled.is_set():
                        self.translation.send_hook_control_command("cancel_scan",{"job_id":scan["job_id"]})
                        task.check()
                if scan["error"]:
                    raise RuntimeError(scan["error"])
                if scan.get("cancelled"):
                    raise TaskCancelled()
            finally:
                # Wait for an in-flight chunk before the task closes its snapshot.
                with self.state_lock:
                    self._scan = None
        task.check()
        batch_size = 200
        for offset in range(0,len(snapshot),batch_size):
            task.check()
            rows = snapshot.read(offset,batch_size)
            with self.state_lock:
                task.check()
                if not task.state.get('fixed_context') and self.scope() != scan_scope:
                    raise TaskCancelled()
                repository.observe_sources(rows, scope=repository.scope_token(), check=task.check)
            # Drain each small batch outside the repository lock so cancellation
            # and scope changes do not wait for thousands of queued writes.
            repository.flush()
            task.progress(offset+len(rows),len(snapshot),str(tr("workbench.scanning")))
        if characters:
            with self.state_lock:
                task.check()
                if self.scope() != scan_scope:
                    raise TaskCancelled()
                collect_names = self.config.get('auto_collect_names', True)
            if collect_names:
                profiles = [{'character_id': identity, 'who': name} for identity, name in characters.items()]
                token = call_cancelled.set(task.cancelled)
                try:
                    repository.import_character_profiles(repository.game_id, profiles, character_revision)
                finally:
                    call_cancelled.reset(token)
                task.check()
                self.name_changed(repository.game_id, repository.target_lang)
        self.publish("texts",task.state["scope"])
        return snapshot

    @state_operation
    def task_failures(self):
        scope = self.scope()
        if not self.translation_failures.count(scope):
            return {"scope": scope, "count": 0}
        repository = self.repository(scope)
        try:
            self.translation_failures.prune(scope, repository)
            return {"scope": scope, "count": self.translation_failures.count(scope)}
        finally:
            repository.close()

    def start_task(self, kind, params):
        with self._task_start_lock:
            return self._start_task(kind, params)

    def _start_task(self, kind, params):
        scope = self.scope()
        if not scope["game_id"]:
            raise ValueError("Select a game first")
        if kind in ("scan", "full_translate"):
            target = self._scan_target(scope["game_id"])
            if target and target.capabilities.runtime_scan and not self.engine_adapter(target.engine).scan:
                selected = self.session.state.target
                if selected is None or selected.cache_id != scope["game_id"]:
                    path = self.library.launch_path(scope["game_id"])
                    with self.state_lock:
                        if scope != self.scope():
                            raise TaskCancelled()
                        if self.tasks.active:
                            raise ValueError("A workbench task is already running")
                    # Selection invalidates the old scope. Create this task only
                    # after it completes so it cannot cancel its own scan.
                    self.session.select_game(path)
                    selected_scope = self.scope()
                    if any(selected_scope[key] != scope[key] for key in ("game_id", "target_lang")):
                        raise TaskCancelled()
                    scope = selected_scope
        config = deepcopy(self.config)
        options = RequestOptions(batch_service=self.translation.batch_service, plugin_registry=self.plugin_registry, admission=self.translation.admission, priority="background", purpose="workbench")
        def operation(task):
            repository = task.retain(self.repository(scope))
            token = repository.scope_token()
            valid = lambda:self.scope()==scope and repository.scope_token()==token and not task.cancelled.is_set()
            if kind == "plugin":
                manifest = self.plugin_registry.require(self.config,params["plugin_id"])
                services = task.retain(HostServices(config,registry=self.plugin_registry,game_id=scope["game_id"],game_title=repository.get_game_title(scope["game_id"]),
                    cache=repository,current_source=params.get("current_source",self.translation.last_displayed_data.get("what","")),
                    full_scan=lambda cancel:self.scan(task,repository),
                    media=self.media, options=options,
                    valid=valid,cancel=task.cancelled,ui=lambda method,p:self._plugin_ui(task,method,p)))
                context_id = uuid.uuid4().hex
                runtime = self.plugin_registry.runtime
                from renpylens_sdk.contracts import CallIdentity
                owner = CallIdentity(manifest.id,runtime.scopes[manifest.id].generation)
                with self.state_lock:self._command_contexts[context_id] = (owner,services)
                try:
                    return self.plugin_registry.invoke(manifest,"command",{"command_id":params["command_id"],"context":{
                        **services.metadata(manifest), "inputs":params.get("inputs", {}), 'command_context':context_id}},
                        handler=services.handle,cancel=task.cancelled,timeout=None)
                finally:
                    with self.state_lock:self._command_contexts.pop(context_id,None)
            if kind == "retry_failed":
                self.translation_failures.prune(scope, repository)
                snapshot = task.retain(TextSnapshot(self.translation_failures.rows(scope)))
            else:
                snapshot = self.scan(task,repository) if kind in ("scan","full_translate") else task.retain(TextSnapshot(repository.iter_scope(scope["game_id"],scope["target_lang"])))
            if kind == "scan":
                return {"count":len(snapshot)}
            runner = BulkTranslation(task=task, scope=scope, config=config, repository=repository,
                failures=self.translation_failures, client_factory=create_translator, valid=valid,
                 foreground_pending=self.translation.foreground_translation_pending,
                commit_lock=self.state_lock, publish=self.publish, admission=options.admission, plugin_registry=self.plugin_registry, batch_service=self.translation.batch_service)
            try:
                return runner.run(snapshot, retry_failed=kind == "retry_failed")
            finally:
                if runner.shared_names_changed:
                    self.name_changed(scope['game_id'], scope['target_lang'])
        metadata = {key:params[key] for key in ("plugin_id","command_id","panel_id") if key in params}
        with self.state_lock:
            if scope != self.scope():
                raise TaskCancelled()
            return self.tasks.start(kind,scope,operation,**metadata)

    def command_call(self, method, params):
        """Route a declared workbench service call to its captured command scope."""
        from renpylens_sdk.contracts import call_identity, ServiceError
        with self.state_lock:entry = self._command_contexts.get(params['context'])
        if entry is None:raise ServiceError('CONTEXT_REQUIRED','The workbench command has ended')
        owner,services = entry
        if call_identity.get()!=owner:raise ServiceError('RESOURCE_OWNER','Command context belongs to another plugin generation')
        return services.command_call(method,params)

    def _plugin_ui(self, task, method, params):
        if method == "progress":
            task.progress(params.get("done",0),params.get("total",0),params.get("message",""))
        elif method == "log":
            journal.emit("plugins", "plugin.message", params.get("message", ""), body=True)
        else:
            return self.host_call("ui."+method,params)

    @journal.operation('workbench', 'character.saved')
    def save_character(self, params, *, add=False):
        operation = self.cache.characters.add if add else self.cache.characters.update
        try:
            operation(**params, target_lang=self.config['target_lang'])
        except sqlite3.IntegrityError as exc:
            raise ValueError(str(tr("characters.exists"))) from exc
        self.name_changed(params['game_id'], self.config['target_lang'])

    @journal.operation('workbench', 'character.deleted')
    def delete_character(self, params):
        self.cache.characters.delete(**params)
        self.name_changed(params['game_id'], self.config['target_lang'])

    def name_changed(self, game_id, target_lang):
        self.publish('characters', {'game_id': game_id})
        self.publish('texts', {**self.scope(), 'game_id': game_id, 'target_lang': target_lang})
        if target_lang == self.config['target_lang']:
            self.translation.names_edited(game_id)

    def set_interface_name(self, params):
        saved = self.cache.set_interface_name(**params)
        self.name_changed(saved['game_id'], saved['target_lang'])
        return saved

    def move_to_names(self, params):
        saved = self.cache.move_to_names(**params)
        self.name_changed(saved['game_id'], saved['target_lang'])
        return {'character_id': saved['interface_name']['linked']['character_id']}

    @journal.operation('workbench', 'text.retranslated')
    @journal.purpose("retranslate")
    def retranslate_entry(self, params):
        scope = {"game_id":params["game_id"],"target_lang":params["target_lang"]}
        with self.request() as (cancelled, valid), closing(self.repository(scope)) as repository:
            token = repository.scope_token()
            selected = repository.lookup(scope["game_id"],scope["target_lang"],params["source"],id=params.get("id", ""))
            if selected is None:raise ValueError("Text is outside the current scope")
            identity=selected["id"]
            config = deepcopy(self.config)
            options = RequestOptions(batch_service=self.translation.batch_service, plugin_registry=self.plugin_registry, admission=self.translation.admission, cancel_event=cancelled, purpose='retranslate')
            self.translation.acquire_foreground_job()
            try:
                def progress(event):
                    with self.state_lock:
                        if params.get("request_id") and valid() and repository.scope_token() == token:
                            self.publish("retranslation_progress", {**scope, "source":params["source"], "id":identity,
                                "request_id":params["request_id"], "text":visible_stream_text(event.text, pending=event.state == "partial"),
                                "state":event.state})
                progress_updates = ProgressThrottle(progress)
                try:
                    with closing(create_translator(config["translation_engine"], config, options=options)) as client:
                        request = BatchRequest.from_texts([params['source']], ids=[identity],
                            source_lang=config['source_lang'], target_lang=scope['target_lang'],
                            game_title=repository.get_game_title(scope['game_id']),
                            characters=repository.translation_context(scope['game_id'], [selected]))
                        outcome = client.translate_batch(request, on_progress=progress_updates)
                        translated = outcome.require_values()[0]
                finally:
                    progress_updates.close()
                quality = validate_translation(params['source'], translated)
                if not quality.valid:
                    raise ValueError("Translation does not pass validation")
                with self.state_lock:
                    name_revision = params.get('expected_name_revision')
                    if name_revision is not None:
                        if not valid() or token != repository.scope_token():
                            raise TaskCancelled()
                        result = repository.save_edit(
                            **scope, id=identity, source=selected['source'], translation=quality.text,
                            expected_version=params['expected_version'], expected_name_revision=name_revision, machine=True)
                        self.name_changed(**scope)
                    else:
                        repository.commit_machine([{'id':identity,'source':params['source'], 'translation':quality.text,
                            'speaker_translation':outcome.speaker_translations.get(0, '')}],
                            scope=token, replace_machine=True, replace_manual=True, valid=valid,
                            expected_versions={identity:params['expected_version']})
                        result = repository.lookup(scope["game_id"],scope["target_lang"],id=identity)
                    if (scope["game_id"] == self.cache.game_id and scope["target_lang"] == self.cache.target_lang
                            and identity == self.translation.current_entry_id):
                        self.translation.refresh_current_display_from_cache()
                    self.refresh()
                return result
            finally:
                self.translation.release_foreground_job()

    @state_operation
    def select_scope(self, game_id):
        if game_id != self.scope()["game_id"]:
            self.invalidate_scope()
        self.selected_game = game_id
        return self.scope()

    @journal.operation('workbench', 'text.saved')
    def save_text(self, params):
        if not params["target_lang"]:
            return self.cache.save_edit(**params)
        source, translation = params["source"], params["translation"]
        result = validate_translation(source, translation)
        if translation.strip() and (not result.valid or result.text != translation.strip()):
            raise ValueError("Translation does not pass validation")
        saved = self.cache.save_edit(**params)
        self.translation_failures.discard(params, saved['id'])
        if saved.get('interface_name', {}).get('linked'):
            self.name_changed(saved['game_id'], saved['target_lang'])
        self.refresh()
        self.translation.refresh_current_display_from_cache()
        return saved

    @state_operation
    def delete_text(self, params):
        self.cache.delete_entry(**params)
        if not params["target_lang"]:
            return
        self.translation_failures.discard(params, params['id'])
        self.refresh()

    @state_operation
    @journal.operation('workbench', 'texts.cleared')
    def clear_texts(self, params):
        include_names = params.get('include_names', True)
        self.invalidate_scope()
        if self.scope()["game_id"] == self.cache.game_id:
            self.translation.reset_branch_prefetch(discard_results=True)
            self.translation.text_generation += 1
        self.translation_failures.clear(scope=self.scope())
        repository = self.repository(self.scope())
        try:
            repository.clear(include_manual=params.get("include_manual",False), include_names=include_names)
            if repository.game_id == self.cache.game_id:
                self.cache.clear(include_manual=params.get("include_manual",False))
        finally:
            repository.close()
        if include_names:
            self.publish('characters', {'game_id':self.scope()['game_id']})
            if self.scope()['game_id'] == self.cache.game_id:
                self.translation.refresh_current_display_from_cache()
        self.refresh()

    @journal.operation('workbench', 'changes.previewed')
    def preview_changes(self, params, *, owner=None):
        scope = self.scope()
        if len(params["results"]) > 2000:
            raise ValueError("Preview at most 2000 entries per request")
        rows = []
        seen = set()
        for item in params["results"]:
            source = item["source"]
            if item["id"] in seen:
                raise ValueError("Text identity does not match this scope")
            seen.add(item["id"])
            existing = self.cache.lookup(scope["game_id"],scope["target_lang"],id=item["id"])
            if existing is None or existing["source"] != source:
                raise ValueError("Text is outside the current scope")
            guard = validate_translation(source,item["translation"])
            rows.append({**item,"translation":guard.text,"valid":guard.valid,
                         "previous_translation":existing["translation"],"version":existing["version"]})
        token = uuid.uuid4().hex
        snapshot = TextSnapshot(rows)
        with self.state_lock:
            if scope != self.scope():
                snapshot.close()
                raise ValueError("The text scope has changed")
            self._previews[token] = {"scope":scope,"snapshot":snapshot,"owner":owner}
        return {"id":token,"scope":scope,"entries":rows}

    @journal.operation('workbench', 'changes.committed')
    @state_operation
    def commit_changes(self, params, *, owner=None):
        with self.state_lock:
            if self._previews[params['preview_id']]['owner'] != owner:
                raise ValueError('This preview belongs to another window')
            preview = self._previews.pop(params["preview_id"])
        try:
            if preview["scope"] != self.scope():
                raise ValueError("The text scope has changed")
            requested = set(params["ids"])
            if params.get("mode","fill_missing") not in {"fill_missing","replace_machine"}:
                raise ValueError("Unknown write mode")
            rows = [row for row in preview["snapshot"] if row["id"] in requested and row["valid"]]
            repository = self.repository(self.scope())
            try:
                changed = repository.commit_machine(rows, scope=repository.scope_token(),
                    replace_machine=params.get('mode') == 'replace_machine',
                    expected_versions={row['id']:row['version'] for row in rows},
                    strict_versions=True,
                    valid=lambda:preview['scope']==self.scope())
            finally:
                repository.close()
            self.publish("texts",self.scope())
            return {"written":len(changed)}
        finally:
            preview["snapshot"].close()

    def _draft_registry(self):
        if self.drafts is None:
            from core.workbench_drafts import WorkbenchDraftRegistry
            self.drafts = WorkbenchDraftRegistry()
        return self.drafts

    @staticmethod
    def _issue_ref(table, value, limit):
        token = secrets.token_urlsafe(18)
        table[token] = value
        if len(table) > limit:
            del table[next(iter(table))]
        return token

    @state_operation
    def agent_query(self, params, *, auth_generation):
        game, lang = params['game_id'], params['target_lang']
        offset, limit = params.get('offset', 0), params.get('limit', 20)
        status, kind = params.get('status', 'all'), params.get('entry_type')
        if (not 1 <= limit <= 50 or offset < 0 or status not in ('all', 'missing', 'manual')
                or kind not in (None, 'dialogue', 'choice', 'interface')):
            raise ServiceError('INVALID_ARGUMENT', 'Invalid workbench query')
        filters = {'entry_type': kind} if kind else {}
        page = self.cache.query(game, lang, offset=offset, limit=limit,
                                search=params.get('search', ''), status=status, **filters)
        scope_ref = self._issue_ref(self._agent_scopes, (game, lang, auth_generation), 64)
        entries = []
        for row in page['entries']:
            ref = self._issue_ref(self._agent_entries, (game, lang, row['id'], auth_generation), 4096)
            kind = row['entry_type']
            entries.append(dict(entry_ref=ref, source=row['source'], translation=row['translation'],
                                version=str(row['version']), is_manual=bool(row['is_manual']),
                                entry_type=kind if kind in ('choice', 'interface') else 'dialogue'))
        result = dict(status='available', domain='full_library_qa', scope_ref=scope_ref,
                      entries=entries, total=page['total'])
        if offset + len(entries) < page['total']:
            result['next_offset'] = offset + len(entries)
        return result

    def _purge_agent_previews(self, now):
        for token, preview in list(self._agent_previews.items()):
            if preview['expires_at'] <= now:
                self._agent_previews.pop(token)['snapshot'].close()

    @state_operation
    def clear_agent_state(self):
        self._agent_scopes.clear()
        self._agent_entries.clear()
        while self._agent_previews:
            self._agent_previews.popitem()[1]['snapshot'].close()

    @staticmethod
    def _agent_entry(ref, code=None):
        if not code:
            return dict(entry_ref=ref, status='available')
        if code in ('MANUAL_PROTECTED', 'SHARED_NAME_PROTECTED', 'DRAFT_CONFLICT'):
            status = 'requires_interaction'
        elif code in ('VERSION_CONFLICT', 'STALE_SCOPE'):
            status = 'stale'
        else:
            status = 'unsupported'
        return dict(entry_ref=ref, status=status, code=code)

    @state_operation
    def agent_preview(self, params, *, auth_generation):
        self._purge_agent_previews(time.monotonic())
        scope = self.scope()
        game, lang = scope['game_id'], scope['target_lang']
        if self._agent_scopes.get(params.get('scope_ref')) != (game, lang, auth_generation):
            raise ServiceError('STALE_SCOPE', 'Query the selected scope again')
        changes, mode = params.get('changes'), params.get('mode', 'fill_missing')
        if (not isinstance(changes, list) or not 1 <= len(changes) <= 50
                or mode not in ('fill_missing', 'replace_machine')):
            raise ServiceError('INVALID_ARGUMENT', 'Invalid workbench changes')
        refs = {}
        for change in changes:
            ref = change['entry_ref']
            binding = self._agent_entries.get(ref)
            if not binding or binding[:2] != (game, lang) or binding[3] != auth_generation:
                raise ServiceError('STALE_SCOPE', 'Query this entry again')
            if binding[2] in refs:
                raise ServiceError('INVALID_ARGUMENT', 'Duplicate workbench entry')
            refs[binding[2]] = ref

        dirty = set(self._draft_registry().conflicts(game, lang, list(refs)))
        rows, entries = [], []
        for identity, change in zip(refs, changes):
            current = self.cache.lookup(game, lang, id=identity, for_edit=True)
            if identity in dirty:
                code = 'DRAFT_CONFLICT'
            elif not current or str(current['version']) != change['expected_version']:
                code = 'VERSION_CONFLICT'
            else:
                quality = validate_translation(current['source'], change['translation'])
                code = machine_conflict(current, quality, shared=current.get('interface_name', {}).get('linked'),
                    replace_machine=mode == 'replace_machine', policy=getattr(self.cache, 'name_policy', None))
                if not code:
                    rows.append(dict(id=identity, source=current['source'], version=current['version'],
                                     translation=quality.text))
            entries.append(self._agent_entry(refs[identity], code))

        if len(rows) != len(changes):
            return dict(status='requires_interaction', entries=entries, committable=False)
        token = secrets.token_urlsafe(24)
        snapshot = TextSnapshot(rows)
        self._agent_previews[token] = dict(scope=scope, auth_generation=auth_generation, mode=mode,
            entry_refs=refs, snapshot=snapshot, expires_at=time.monotonic() + 300)
        if len(self._agent_previews) > 8:
            self._agent_previews.pop(next(iter(self._agent_previews)))['snapshot'].close()
        return dict(status='available', entries=entries, committable=True, preview_id=token, expires_in=300)

    @state_operation
    def agent_commit(self, params, *, auth_generation, recheck_control=None):
        now = time.monotonic()
        preview = self._agent_previews.pop(params.get('preview_id'), None)
        self._purge_agent_previews(now)
        if preview is None:
            raise ServiceError('PREVIEW_NOT_FOUND', 'Preview not found')
        with closing(preview['snapshot']) as snapshot:
            if preview['expires_at'] <= now:
                raise ServiceError('PREVIEW_EXPIRED', 'Preview expired')
            scope, refs = preview['scope'], preview['entry_refs']
            if preview['auth_generation'] != auth_generation or scope != self.scope():
                raise ServiceError('STALE_SCOPE', 'Preview scope changed')
            rows = list(snapshot)
            game, lang = scope['game_id'], scope['target_lang']
            try:
                with self._draft_registry().reserve_commit(game, lang, list(refs)):
                    if scope != self.scope():
                        raise ServiceError('STALE_SCOPE', 'Preview scope changed')
                    if recheck_control:
                        recheck_control()
                    with closing(self.repository(scope, atomic=True)) as repository:
                        changed = repository.commit_machine(rows, scope=repository.scope_token(),
                            replace_machine=preview['mode'] == 'replace_machine', replace_manual=False,
                            create_missing=False, expected_versions={r['id']: r['version'] for r in rows},
                            strict_versions=True, require_all=True, valid=lambda: scope == self.scope())
            except BatchConflictError as error:
                conflicts = [self._agent_entry(refs[c['id']], c['code']) for c in error.conflicts]
            except ServiceError as error:
                if error.code != 'DRAFT_CONFLICT':
                    raise
                conflicts = [self._agent_entry(refs[i], error.code) for i in error.entry_ids]
            else:
                self.publish('texts', scope)
                refresh = self.cache.game_id == game and self.config['target_lang'] == lang
                if refresh:
                    self.translation.refresh_current_display_from_cache()
                return dict(status='available', written=len(changed), conflicts=[], refresh=refresh)
            interaction = any(c['status'] == 'requires_interaction' for c in conflicts)
            return dict(status='requires_interaction' if interaction else 'stale',
                        written=0, conflicts=conflicts, refresh=False)
