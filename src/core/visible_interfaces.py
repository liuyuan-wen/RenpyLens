"""Resolve visible typed controls from published inputs and archive separately."""
from collections import OrderedDict
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager, nullcontext
from contextvars import copy_context
from core.translation_preview import names_for_archive
from threading import Lock
from types import SimpleNamespace
import re
import time

from characters import CharacterContextIndex, character_context
from core import logging as journal
from core.game_submission import game_submission_allowed, submission_paused
from core.interface_translation import (
    _foreground_interface_value, _interface_request_policy, _names_stamp, foreground_interface_ids,
    interface_registrations, typed_bindings, typed_interface_id, typed_local_value,
    _split_interface_records, _resolve_interface_parts,
)
from core.interface_names import InterfaceNames, interface_usage, untranslated_name_echo
from core.presentation_text import resolve_template
from core.interface_localization import translated_speaker, ui_name_labels
from renpylens_sdk.contracts import ServiceError, call_cancelled, call_identity
from renpylens_sdk.names import checked_batch_name_updates
from renpylens_sdk.translation_quality import validate_translation
from renpylens_sdk.translation_types import BatchRequest, TranslationHistoryEntry
from renpylens_sdk.interface_text import has_interface_text, NUMBER_TOKEN
from renpylens_sdk.typography import checked_spans
from renpylens_semantics.text_markup import plain_template, translation_ranges
from renpylens_semantics.render_pack import (
    UI_FIELD, VARIABLE_TOKEN, localize_ui_values, render_ui_values, shared_ui_id, shared_ui_key, ui_name_key, ui_source, ui_values,
)
from renpylens_semantics.story_identity import digest
from request_policy import RequestOptions, RequestPriority, admission_priority, admission_relevant, request_reasoning, transport_admitted
from translation_stream import visible_stream_text
from translator import create_translator


class VisibleInterfaces:
    def __init__(self, host):
        self.host = host
        self.runtime_story = None
        self.view = None
        self.catalog = None
        self.lock = Lock()
        self.results = OrderedDict()
        self.inflight = {}
        self.readers = {}
        self.partials = {}
        self.delivering = {}
        self.clients = OrderedDict()
        self.client_epoch = 0
        self.epoch = 0
        self.closed = False
        self.alignments = OrderedDict()
        self.alignment_jobs = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ui-text-alignment')
        self.delivery_jobs = ThreadPoolExecutor(max_workers=2,thread_name_prefix='ui-text-delivery')

    def close(self):
        with self.lock:
            self.closed = True
        self.retire_clients()
        self.alignment_jobs.shutdown(wait=False,cancel_futures=True)
        self.delivery_jobs.shutdown(wait=False,cancel_futures=True)

    def retire_clients(self):
        with self.lock:
            self.client_epoch += 1
            clients = tuple(self.clients.values())
            self.clients.clear()
        for client in clients:
            client.close()

    def invalidate(self):
        with self.lock:
            self.epoch += 1

    @contextmanager
    def lease_client(self, config, priority):
        host = self.host
        service = host.batch_service
        cancellation = getattr(host, 'cancel', None)
        signature = call_identity.get(), id(service), id(cancellation), priority, digest(config)
        with self.lock:
            if self.closed or host.closing:
                raise CancelledError('Interface translation is closed')
            key = next((key for key in reversed(self.clients) if key[0] == signature), None)
            client = self.clients.pop(key) if key else None
            epoch = self.client_epoch
        if client is None:
            client = create_translator(config['translation_engine'], config,
                options=RequestOptions(batch_service=service, plugin_registry=getattr(host, 'plugin_registry', None),
                    admission=host.admission, purpose='interface', priority=priority, cancel_event=cancellation))
        reusable = True
        try:
            yield client
        except ServiceError as error:
            reusable = error.code not in ('RESOURCE_EXPIRED', 'RESOURCE_OWNER', 'SERVICE_UNAVAILABLE', 'PLUGIN_STOPPED')
            raise
        finally:
            with self.lock:
                if (reusable and not self.closed and not host.closing
                        and epoch == self.client_epoch
                        and cancellation is getattr(host, 'cancel', None)):
                    self.clients[(signature, id(client))] = client
                    client = self.clients.popitem(last=False)[1] if len(self.clients) > 8 else None
            if client is not None:
                client.close()

    def alignment_spans(self, scope):
        with self.lock:
            results = tuple(self.alignments.items())
        by_entry = {}
        for (key,identity,version,value,_),spans in results:
            if key==scope and spans:
                by_entry.setdefault((identity,version,value),[]).extend(spans)
        return by_entry

    def export_alignments(self, scope, units, spans_by_entry=None):
        by_entry = self.alignment_spans(scope) if spans_by_entry is None else spans_by_entry
        if not by_entry:
            return units
        return [dict(unit,style_spans=[*unit.get('style_spans',()),*spans])
                if unit['role']=='shared_ui' and (spans:=by_entry.get((
                    unit['entry_id'],unit['entry_version'],unit['translation']))) else unit for unit in units]

    def align_cached(self, scope, row, ranges, game, config):
        identity = row['id']
        version = row.get('entry_version',row.get('version'))
        value = row['translation']
        wanted = tuple(tuple(item['source_range']) for item in ranges)
        if set(wanted).issubset(tuple(item.get('source_range',())) for item in row.get('style_spans',())):
            return
        key = scope,identity,version,value,wanted
        with self.lock:
            if key in self.alignments or self.host.closing:
                return
            if len(self.alignments) >= 256:
                cached = next((entry for entry, spans in self.alignments.items() if spans is not None), None)
                if cached is None:
                    return
                del self.alignments[cached]
            self.alignments[key] = None
        try:
            self.alignment_jobs.submit(copy_context().run,self._align,key,row,ranges,game,config)
        except RuntimeError:
            with self.lock:
                self.alignments.pop(key, None)
            if not self.host.closing:
                raise

    def _align(self, key, row, ranges, game, config):
        scope,identity,version,value,wanted=key
        try:
            view=self.view
            if self.host.closing or not view or view[0]!=scope:
                return
            request=BatchRequest.from_texts([row['source']],source_lang=config['source_lang'],
                target_lang=config['target_lang'],game_title=game['title'],ids=[identity],
                typographies=[{'spans':ranges}],history=[TranslationHistoryEntry(row['source'],value)],
                collect_name_translations=False)
            if not game_submission_allowed():
                return
            admission = admission_relevant.set(lambda: not self.host.closing and
                (current := self.view) is not None and current[0] == scope)
            try:
                with self.lease_client(config, 'background') as client, journal.scope(
                        game_id=scope[0], target_lang=scope[1], generation=self.epoch):
                    result=client.translate_batch(request)
            finally:
                admission_relevant.reset(admission)
            spans=result.style_spans.get(0,[])
            if result.error or result.translations!=[value] or set(wanted)!={
                    tuple(item.get('source_range',())) for item in spans}:
                return
            with self.lock:
                current=self.view
                saved=current[1].get(identity) if current and current[0]==scope else None
                if (not saved or saved.get('entry_version',saved.get('version'))!=version
                        or saved['translation']!=value or key not in self.alignments):
                    return
                self.alignments[key]=spans
            with self.host._render_projection_lock:
                self.host._render_cache_export=None
                self.host._render_alignment_revision = getattr(self.host, '_render_alignment_revision', 0) + 1
            if not self.host.closing:
                self.host.refresh_texts()
        except CancelledError:
            pass
        except Exception as error:
            if not submission_paused(error):
                journal.exception('translation','translation.ui_alignment_failed',error,entry_id=identity)
        finally:
            with self.lock:
                if self.alignments.get(key) is None:
                    self.alignments.pop(key,None)

    @staticmethod
    def prepare_view(scope, rows, profiles, name_snapshot, units):
        saved = {key:row for key,row in rows.items() if row['entry_type']=='interface'}
        for unit in units:
            if unit['role']=='shared_ui':
                identity = unit['entry_id']
                saved[identity] = {**saved.get(identity,{}), **unit, 'entry_type':'interface'}
        return scope, saved, profiles, name_snapshot

    def publish(self, scope, rows, profiles, name_snapshot, units=()):
        view = self.prepare_view(scope, rows, profiles, name_snapshot, units)
        self.view = view
        self.discard_ui_echoes(view)

    def discard_ui_echoes(self, view):
        scope, saved, profiles, _ = view
        runtime = self.runtime_story
        config = self.host.config
        story_scope = runtime.scope(config) if runtime else ()
        if story_scope[:2] == scope[:2] and not config.get('keep_original_names', False):
            names = InterfaceNames(profiles)
            echoes = [row for row in saved.values() if not row.get('is_manual') and not interface_usage(row)
                      and row['source'] == row.get('translation') and untranslated_name_echo(
                          row['source'], row['translation'], names.association(row).get('linked'), config)]
            if echoes and self.view is view:
                try:
                    runtime.discard_ui_echoes(story_scope, echoes)
                except OSError as error:
                    journal.exception('translation','presentation.index_write_failed',error)

    def refresh_profiles(self, scope, profiles, name_snapshot):
        view = self.view
        if view and view[0]==scope:
            self.view = scope, view[1], profiles, name_snapshot

    def _variable_ui_line(self, line, view, address, config):
        cleaned = line.strip()
        if not cleaned:
            return None
        saved, profiles = view[1], view[2]
        stamp = _names_stamp(config)
        labels = ui_name_labels(config, profiles)
        exact_labels = labels.copy()
        confirmed_variables = set()
        if not config.get('keep_original_names', False):
            # Only concrete-text matching lacks the live control's variable:
            # a shared row's saved [S] can be an example for the current [Z].
            # Keep exact variable/value keys; add spelling-only names locally
            # when every matching person agrees, never to published UI labels.
            names = {}
            for profile in profiles:
                if profile.get('entity_type') != 'person':
                    continue
                confirmed_variables.update(variable for variable in profile.get('variable_ids', ())
                                           if variable and not variable.startswith('name:'))
                spellings = {profile['display_name']:profile.get('translated_name')}
                spellings.update((alias['source'],alias.get('translation')) for alias in profile.get('aliases', ()))
                spellings.update(profile.get('observed_name_translations', {}))
                for source, value in spellings.items():
                    source = ui_source(source)
                    if source:
                        names.setdefault(source,set()).add(translated_speaker(value,source,profile.get('character_id','')))
            for source, values in names.items():
                if len(values) == 1 and (name := next(iter(values))):
                    labels[ui_name_key('',source)] = name
        def lookup(identity):
            row = saved.get(identity)
            return row if row and (row.get('is_manual') or 'ui_name_ref' in row) else self.results.get((address, identity), row)
        candidates = {}
        for identity, row in saved.items():
            structure = row.get('number_structure') or ()
            if row.get('template') and structure and structure[0].startswith('variable:'):
                candidates[identity] = row
        for (row_address, identity), row in self.results.items():
            if row_address == address:
                structure = row.get('number_structure') or ()
                if row.get('template') and structure and structure[0].startswith('variable:'):
                    candidates.setdefault(identity, row)
        ordered = sorted(
            candidates.items(),
            key=lambda item: (
                bool((lookup(item[0]) or item[1]).get('is_manual')),
                len(VARIABLE_TOKEN.sub('', item[1]['source'])),
            ),
            reverse=True,
        )
        for identity, row in ordered:
            current = lookup(identity)
            if not current or not current.get('translation'):
                continue
            if not current.get('is_manual') and stamp and current.get('interface_names_checked') != stamp:
                continue
            template = row['template']
            key_source, structure, items = shared_ui_key(cleaned, template)
            if key_source == row['source'] and list(structure) == list(row.get('number_structure') or ()):
                # Use the same stripped fields as shared_ui_key/localize_ui_values:
                # variables inside style attributes or comments are not slots.
                fields = list(UI_FIELD.finditer(plain_template(template)))
                local_labels = (labels if fields and all(field.group(1) in confirmed_variables for field in fields)
                                else exact_labels)
                localized = localize_ui_values(template, structure, items, local_labels)
                rendered = render_ui_values(current['translation'], structure, localized)
                if rendered:
                    return rendered
        return None

    def variable_ui_value(self, source):
        """Resolve a concrete single-line caption through a cached variable UI template."""
        host, view = self.host, self.view
        scope = host.cache.game_id, host.config['target_lang'], host.render_policy()
        if not view or view[0] != scope:
            return None
        address = scope, self.epoch
        with self.lock:
            value = self._variable_ui_line(str(source or ''), view, address, host.config)
        current_scope = host.cache.game_id, host.config['target_lang'], host.render_policy()
        return value if self.view is view and address == (current_scope, self.epoch) else None

    def screen_value(self, source, token_values=None, *, resolve=True):
        """Project completed UI rows before their asynchronous archive finishes."""
        host,view = self.host,self.view
        scope = host.cache.game_id,host.config['target_lang'],host.render_policy()
        published = view is not None and view[0] == scope
        address = scope,self.epoch
        with self.lock if published else nullcontext():
            def lookup(identity):
                if not published:
                    saved = host.cache.get_entry(identity)
                    if saved and saved.get('is_manual'):
                        return saved
                    with self.lock:
                        return self.results.get((address,identity),saved)
                saved = view[1].get(identity)
                return saved if saved and (saved.get('is_manual') or 'ui_name_ref' in saved) else self.results.get((address,identity),saved)
            translated=[]
            for line in re.split(r'(\r\n|\r|\n)',source):
                # Captured pages number placeholders across the whole page;
                # each native control numbers its own placeholders from zero.
                rendered=resolve_template(line,token_values or {})
                parts = _split_interface_records(scope[0], lookup, rendered, None)
                if len(parts) == 1 and parts[0][1] and parts[0][1]['number_structure']:
                    manual = lookup(shared_ui_id(scope[0], ui_source(rendered)))
                    canonical = lookup(parts[0][1]['machine_id'])
                    if (manual and manual.get('is_manual') and manual.get('translation')
                            and not (canonical and canonical.get('is_manual'))):
                        translated.append(rendered[:len(rendered)-len(rendered.lstrip())] +
                                          manual['translation'] + rendered[len(rendered.rstrip()):])
                        continue
                if published and resolve and len(parts) == 1 and parts[0][1] is not None:
                    record = parts[0][1]
                    exact_saved = lookup(record['machine_id']) or lookup(record['legacy_id'])
                    if not (exact_saved and exact_saved.get('is_manual')):
                        variable_match = self._variable_ui_line(rendered, view, address, host.config)
                        if variable_match is not None:
                            lead = rendered[:len(rendered) - len(rendered.lstrip())]
                            trail = rendered[len(rendered.rstrip()):]
                            translated.append(lead + variable_match + trail)
                            continue
                contexts = {record['machine_id']:{} for _,record in parts if record}
                value = _resolve_interface_parts(None,parts,resolve=resolve,
                    config=host.config if published else None,contexts=contexts,
                    lookup=lookup,names=InterfaceNames(view[2]) if published else None)
                if value is None:
                    break
                if not resolve:
                    local=[token for _,record in parts if record for token in NUMBER_TOKEN.findall(record['source'])]
                    output=NUMBER_TOKEN.findall(line)
                    remap=dict(zip(local,output))
                    value=NUMBER_TOKEN.sub(lambda match:remap.get(match[0],match[0]),value)
                translated.append(value)
            else:
                value=''.join(translated)
        current_scope=host.cache.game_id,host.config['target_lang'],host.render_policy()
        return value if self.view is view and address==(current_scope,self.epoch) else None

    def translate_lines(self, game, config, entries, valid, *, resolve, cached_only=False, on_partial=None):
        """Use the same requests for plain screen bodies and typed controls."""
        pieces = {}
        controls = []
        output_tokens = {}
        line_ranges = {}
        for entry in entries:
            spans = checked_spans(entry['source'], (entry.get('typography') or {}).get('spans'))
            offset = 0
            parts = re.split(r'(\r\n|\r|\n)',entry['source'])
            bound = []
            values = entry.get('token_values') or {}
            for part in parts:
                start = offset + len(part) - len(part.lstrip())
                offset += len(part)
                if not has_interface_text(part):
                    bound.append((part,None))
                    continue
                source = resolve_template(part.strip(),values)
                key = str(len(controls))
                controls.append(dict(key=key,source=source,purpose='other_ui',context_key=''))
                # A generic screen capture can own the request before the
                # native widget arrives. Include the intervening unstyled
                # runs too, using the same line-local offsets as its template.
                if spans and not values:
                    edges = sorted({0, len(source)} | {
                        pos-start for span in spans for pos in (span['start'], span['end'])
                        if start < pos < start + len(source)})
                    if len(edges) > 2:
                        line_ranges[key] = [dict(start=a, end=b, source_range=[a, b])
                                            for a, b in zip(edges, edges[1:])]
                output_tokens[key] = NUMBER_TOKEN.findall(part)
                bound.append((part,key))
            pieces[entry['id']] = bound

        def project(entry, tokens):
            if resolve:
                return tokens
            return dict(zip((token for token in tokens if NUMBER_TOKEN.fullmatch(token)), output_tokens[entry['key']]))

        def assemble(bound, translations):
            return ''.join(part if key is None else
                part[:len(part)-len(part.lstrip())]+translations[key]+part[len(part.rstrip()):]
                for part,key in bound if key is None or key in translations)

        def progress(values):
            on_partial({identity:assemble(bound, values) if any(values.get(key) for _,key in bound) else ''
                        for identity,bound in pieces.items() if any(key in values for _,key in bound)})

        translations = self.translate(game,config,controls,valid,cached_only=cached_only,
                                      on_partial=progress if on_partial else None, project_tokens=project,
                                      line_ranges=line_ranges)
        if translations is None:
            return None
        return {identity:assemble(bound, translations) if all(key is None or key in translations for _,key in bound) else ''
                for identity,bound in pieces.items()}

    def translate(self, game, config, entries, valid, *, cached_only=False, foreground_pages=(), visible=False, on_ready=None,
                  on_format=None, on_partial=None, project_tokens=None, line_ranges=None):
        view = self.view
        game_id, language = game['cache_id'], config['target_lang']
        view_scope = game_id,language,self.host.render_policy()
        runtime = self.runtime_story
        story_scope = runtime.scope(config) if runtime else ()
        if not valid():
            return None
        rows, bindings, examples = typed_bindings(game_id, entries)
        if line_ranges:
            for entry, identity, tokens in bindings:
                if (not tokens and entry['key'] in line_ranges and rows[identity]['source'] == entry['source']):
                    rows[identity]['typography'] = {'spans': line_ranges[entry['key']]}
        cache = self.host.cache
        scope = view_scope, self.epoch
        cold = view is None or view[0] != view_scope
        if cold and not visible and cached_only and story_scope[:2] != (game_id,language):
            return None
        storage_token = cache.scope_token() if cold or not cached_only else None
        if cold:
            if storage_token[:2] != (game_id,language):
                return {}
            if foreground_pages:
                # A composed caption in history is not proof that its component
                # lines still match the active name policy or manual edits.
                ids, edits = foreground_interface_ids(game_id, bindings, foreground_pages)
                revision = cache.runtime_revision()
                saved = {row['id']:row for row in cache.render_rows(
                    graph_id=self.host.render_candidate_selector(''), ids=sorted(ids | edits | rows.keys()))
                    if row['entry_type'] == 'interface'}
                if revision != cache.runtime_revision():
                    return {}
                # Edits made before registration can have the intended ID as
                # their source instead of their primary key (legacy edit API).
                for key in edits - saved.keys():
                    old = cache.get_entry(key)
                    if old and old.get('is_manual'):
                        saved[key] = old
            else:
                saved = {key:row for key in rows if (row := cache.get_entry(key))}
            if storage_token != cache.scope_token():
                return {}
            view = view_scope, saved, (), None
        saved, profiles, names = view[1:]
        cached_catalog = self.catalog
        if not cached_catalog or cached_catalog[0] is not profiles:
            cached_catalog = self.catalog = profiles, InterfaceNames(profiles), CharacterContextIndex(profiles)
        _, catalog, profile_index = cached_catalog
        if story_scope[:2] == (game_id,language):
            index = runtime.index(story_scope)
            epoch = index.epoch()
            saved = dict(saved)
            for identity,row in rows.items():
                if interface_usage(row) or 'ui_name_ref' in saved.get(identity, {}):
                    continue
                record = index.interface([row['source'],row['number_structure']], epoch)
                if record and (record.get('is_manual') or not saved.get(identity,{}).get('is_manual')):
                    saved[identity] = dict(record,id=identity)
        labels = ui_name_labels(config, profiles)
        if labels:
            for index, (entry, identity, tokens) in enumerate(bindings):
                if tokens and rows[identity]['number_structure'][0].startswith('variable:'):
                    _, structure, values = shared_ui_key(entry['source'], entry.get('template'))
                    values = localize_ui_values(entry.get('template'), structure, values, labels)
                    bindings[index] = (entry, identity, ui_values(structure, values))
        if project_tokens is not None:
            bindings = [(entry, identity, project_tokens(entry, tokens)) for entry, identity, tokens in bindings]
        contexts = {}
        def context_for(identity):
            if identity not in contexts:
                row = rows[identity]
                context, = character_context(profile_index, [dict(row, token_values=examples.get(identity, {}))],
                                             reference_texts=(game['title'],))
                context.update({key:row[key] for key in ('purpose','context_key','template','disambiguation')})
                contexts[identity] = context
            return contexts[identity]

        class LocalContext:
            def __init__(self, identity, source):
                self.identity = identity
                self.source = source

            def get(self, key, default=None):
                if key == 'mentioned_characters' and not profile_index.has_alias(self.source):
                    return default
                return context_for(self.identity).get(key, default)
        cancellation = call_cancelled.get()
        owner_scope = scope, storage_token

        def reading():
            return (not (cancellation and cancellation.is_set()) and valid()
                    and not self.host.closing and scope[1] == self.epoch
                    and (self.host.cache.game_id, self.host.cache.target_lang) == scope[0][:2]
                    and scope[0][2] == self.host.render_policy())

        new, waiting, values, local, cached_spans = {}, {}, {}, {}, {}
        progress_lock = Lock()
        last_progress = {}
        delivered_rows = {}
        last_publish = 0.0

        def publish_partial(force=False):
            nonlocal last_publish
            # A late subscriber reads the latest snapshot after registering.
            # Per-reader serialization prevents replaying stale progress after a live update.
            with progress_lock:
                # The in-flight request is already keyed by storage token.
                # Keep previews local to the live reader and its invalidation
                # epoch. Validated delivery rechecks storage and manual edits.
                if not reading():
                    return
                with self.lock:
                    previews = {key: self.partials[future] for key, future in waiting.items()
                                if future in self.partials and not future.done()}
                    finished = {key: future.result()['translation'] for key, future in waiting.items()
                                if future.done() and future.result()}
                if not previews:
                    return
                current = dict(values)
                current.update({entry['key']:resolve_template(previews.get(key, finished.get(key, '')), tokens)
                                for entry,key,tokens in bindings if key in previews or key in finished})
                now = time.monotonic()
                first = any(value and not last_progress.get(key) for key, value in current.items())
                if current != last_progress and (force or first or now - last_publish >= .05) and reading():
                    last_publish = now
                    last_progress.clear()
                    last_progress.update(current)
                    on_partial(current)

        def ready(completed):
            if not reading() or self.host.cache.scope_token()!=storage_token:
                return
            with progress_lock:
                completed = {key: row for key, row in completed.items()
                             if key in waiting and delivered_rows.get(key) != row}
                delivered_rows.update(completed)
            if completed and (on_ready or on_format) and reading() and self.host.cache.scope_token()==storage_token:
                resolved={entry['key']:resolve_template(completed[key]['translation'],tokens)
                          for entry,key,tokens in bindings if key in completed}
                if on_format:
                    on_format(resolved,{entry['key']:completed[key].get('style_spans',[])
                                        for entry,key,tokens in bindings if key in completed and not tokens})
                else:
                    on_ready(resolved)

        alignments = []
        with self.lock:
            def lookup(identity):
                row = saved.get(identity)
                return row if row and (row['is_manual'] or 'ui_name_ref' in row) else self.results.get((scope,identity),row)
            for entry, identity, tokens in bindings:
                legacy = (cold and bool(foreground_pages) and not interface_usage(entry)
                          and typed_interface_id(game_id, entry) in saved)
                value=typed_local_value(entry,rows[identity],game_id,config,LocalContext(identity, entry['source']),
                                        lookup,legacy=legacy,names=catalog)
                if value is None and entry['purpose']=='other_ui' and not interface_usage(entry):
                    value=_foreground_interface_value(None,entry['source'],foreground_pages,
                        name_stamp=_names_stamp(config),game_id=game_id,lookup=lookup)
                if value is not None:
                    values[entry['key']]=resolve_template(value,tokens)
                    if (not cached_only and not legacy and identity not in saved and (scope, identity) not in self.results
                            and has_interface_text(rows[identity]['source'])
                            and (not rows[identity]['number_structure'] or
                                 validate_translation(rows[identity]['source'], value).valid)):
                        local[identity] = value
                    stored=lookup(identity)
                    if stored and stored['translation']==value and not tokens and not cached_only:
                        if stored.get('style_spans'):
                            cached_spans[entry['key']] = stored['style_spans']
                        ranges=translation_ranges(entry.get('template',entry['source']),rows[identity]['source'])
                        if ranges:
                            alignments.append((stored,ranges))
                elif not cached_only:
                    address=(owner_scope,identity)
                    future=self.inflight.get(address)
                    if future is None:
                        future=self.inflight[address]=Future()
                        self.readers[future] = {}
                        new[identity]=future
                    self.readers[future][reading] = (publish_partial if on_partial else None, ready)
                    waiting[identity]=future
        for stored,ranges in alignments:
            self.align_cached(view[0],stored,ranges,game,config)
        if cached_only:
            return values if reading() and (not cold or storage_token == cache.scope_token()) else {}
        completed = {}
        try:
            try:
                if on_partial:
                    publish_partial()
                if values and reading():
                    if on_format:
                        on_format(values.copy(), cached_spans)
                    elif on_ready:
                        on_ready(values.copy())
                if local and reading():
                    registration = interface_registrations(rows, bindings, catalog, saved.get, config,
                                                            lambda _, identity: local[identity], local)
                    self.host._history_observations.submit(self.register, scope, registration, config)
                if new:
                    for identity in new:
                        context_for(identity)
                    self.request(game,config,scope,rows,saved,contexts,examples,names,new,
                                 storage_token,story_scope,catalog)
            except CancelledError:
                pass
            finally:
                with self.lock:
                    for identity,future in new.items():
                        self.inflight.pop((owner_scope,identity),None)
                        self.partials.pop(future,None)
                        projected = self.delivering.pop(future, None)
                        if not future.done():
                            # The provider failed or the final storage check rejected
                            # this row. Never withdraw another owner's replacement.
                            address = scope, identity
                            if projected is not None and self.results.get(address) is projected:
                                del self.results[address]
                            future.set_result(None)
            for identity,future in waiting.items():
                while reading():
                    try:
                        if row:=future.result(timeout=.05):
                            completed[identity]=row
                        break
                    except TimeoutError:
                        continue
        finally:
            with self.lock:
                for future in waiting.values():
                    readers = self.readers[future]
                    readers.pop(reading,None)
                    if not readers:
                        del self.readers[future]
        shared = {key:row for key,row in completed.items() if key not in new}
        if shared:
            ready(shared)
        values.update({entry['key']:resolve_template(completed[key]['translation'],tokens)
                       for entry,key,tokens in bindings if key in completed})
        return values if reading() and self.host.cache.scope_token() == storage_token else {}

    def _delivery_rows(self, rows, versions, scope, valid):
        # Read the cache's current published records outside the reader lock.
        # A stale projection cannot overrule a later edit or a tombstone.
        if not valid():
            return {}
        selected = {}
        for key, row in rows.items():
            stored = self.host.cache.get_entry(key)
            if stored and stored.get('is_manual'):
                selected[key] = stored
            elif (str(stored['version']) if stored else None) == versions[key]:
                selected[key] = row
        return selected if valid() else {}

    def _publish_delivery(self, rows, jobs, versions, scope, valid, *, final):
        # Both delivery paths publish a checked batch before waking readers.
        # Only the provider's return completes the futures and owns archival.
        selected = self._delivery_rows(rows, versions, scope, valid)
        readers = set()
        with self.lock:
            if self.closed or self.epoch != scope[1]:
                return {}
            current = {key:row for key,row in selected.items() if not jobs[key].done()}
            for key, row in current.items():
                future = jobs[key]
                address = scope, key
                if self.results.get(address) != row:
                    readers.update(self.readers.get(future, ()))
                self.results[address] = row
                self.results.move_to_end(address)
                if final:
                    future.set_result(row)
                else:
                    self.delivering[future] = row
            while len(self.results) > 4096:
                self.results.popitem(last=False)
        # A native control can finish the current screen without subscribing
        # to stream previews. Notify once per changed batch, outside the lock.
        if any(reading() for reading in readers) and valid():
            self.host.interface_results_changed(scope[0])
        return current

    def _deliver_validated(self, rows, jobs, versions, scope, valid):
        accepted = self._delivery_rows(rows, versions, scope, valid)
        with self.lock:
            callbacks = set()
            for key, row in accepted.items():
                future = jobs[key]
                if future.done():
                    continue
                callbacks.update(callback for _, callback in self.readers.get(future, {}).values())
        for callback in callbacks:
            try:
                pending = {key:row for key,row in accepted.items() if not jobs[key].done()}
                current = self._publish_delivery(pending, jobs, versions, scope, valid, final=False)
                if current:
                    callback(current)
            except Exception as error:
                if valid():
                    journal.exception('translation', 'presentation.interface_delivery_failed', error)

    def request(self, game, config, scope, rows, saved, contexts, examples, names, jobs, storage_token,
                story_scope=(), catalog=None):
        host = self.host
        runtime = self.runtime_story
        clear_epoch = runtime.index(story_scope).epoch() if story_scope else None

        def in_scope():
            return (not host.closing and self.epoch == scope[1]
                    and (host.cache.game_id, host.cache.target_lang) == scope[0][:2]
                    and host.render_policy() == scope[0][2])

        def scope_valid():
            return in_scope() and host.cache.scope_token() == storage_token

        delivered = False
        error = None
        with self.lease_client(config, 'foreground') as client:
            ids=list(jobs)
            for offset in range(0,len(ids),20):
                batch=ids[offset:offset+20]

                def has_readers():
                    with self.lock:
                        readers = tuple(reader for key in batch for reader in self.readers[jobs[key]])
                    return any(reader() for reader in readers)

                if not scope_valid() or not game_submission_allowed():
                    break
                if not has_readers():
                    continue
                # Reserve the canonical input before transport. A late overlay
                # reader can observe it while the snapshot owns this request.
                # Both readers must use the same optimistic version.
                versions = {key: host.cache.entry_version(key) for key in batch}
                missing = [rows[key] for key in batch if versions[key] is None]
                if missing:
                    host.cache.observe_sources(missing,
                                               scope=storage_token, preserve_metadata=True)
                    versions.update((row['id'], host.cache.entry_version(row['id'])) for row in missing)
                request=_interface_request_policy(BatchRequest.from_texts(
                    [rows[key]['source'] for key in batch],ids=batch,source_lang=config['source_lang'],
                    target_lang=config['target_lang'],game_title=game['title'],
                    characters=[contexts[key] for key in batch],token_values=[examples[key] for key in batch],
                     typographies=[rows[key].get('typography',{}) for key in batch],
                    collect_name_translations=False),config)
                journal.emit('translation','translation.visible_interface_request',count=len(batch),
                             entry_ids=batch,game_id=scope[0][0],target_lang=scope[0][1],generation=scope[1])
                sent = False

                def claim():
                    nonlocal sent
                    # Admission owns a shared provider condition. Storage
                    # preparation has finished; only check live ownership here.
                    sent = in_scope() and has_readers()
                    return sent

                admission = admission_relevant.set(lambda: in_scope() and (sent or has_readers()))
                rank = admission_priority.set(lambda: RequestPriority.CURRENT_INTERFACE if has_readers()
                                              else RequestPriority.REUSABLE_INFLIGHT)
                ownership = transport_admitted.set(claim)
                reasoning = request_reasoning.set(lambda:dict(effort='off',cached_ahead=0,reason='visible_interface'))
                # The caller that created this job is only one reader. Once
                # admitted, keep valid same-scope results reusable across pages.
                # RPC cancellation is checked inside the service router too.
                # Check storage and policy only at the request boundaries.
                cancellation = call_cancelled.set(SimpleNamespace(
                    is_set=lambda: host.closing or self.epoch != scope[1]))

                def completed_row(key, value, spans):
                    checked = validate_translation(rows[key]['source'], value)
                    name = catalog.association(saved.get(key) or rows[key]).get('linked') if catalog else None
                    if not checked.valid or untranslated_name_echo(rows[key]['source'], checked.text, name, config):
                        return None
                    row = {**rows[key], 'translation':checked.text, 'is_manual':False,
                           'style_spans':spans, 'interface_names_checked':_names_stamp(config)}
                    if name:
                        row['expected_name_revision'] = name['revision']
                        row['keep_source_name'] = bool(config.get('keep_original_names', False)
                                                       and name['entity_type']=='person')
                    return row

                validated_rows = {}

                def progress(update):
                    if not 0 <= update.index < len(batch) or not in_scope():
                        return
                    if update.state not in ('partial','boundary','reset','validated'):
                        return
                    key = batch[update.index]
                    future = jobs[key]
                    if update.state == 'validated':
                        row = completed_row(key, update.text, update.style_spans)
                        if not row:
                            return
                        validated_rows[key] = row
                        # Complete a live batch together. One widget must not
                        # monopolize font preparation or create a separate
                        # render transaction for every row in the same reply.
                        if len(validated_rows) == len(batch):
                            with self.lock:
                                if not self.closed:
                                    self.delivery_jobs.submit(copy_context().run, self._deliver_validated,
                                                              validated_rows.copy(), jobs, versions, scope, scope_valid)
                        return
                    value = '' if update.state == 'reset' else visible_stream_text(
                        update.text, pending=update.state == 'partial')
                    with self.lock:
                        callbacks = tuple(callback for callback, _ in self.readers[future].values() if callback)
                        if self.partials.get(future) == value and update.state == 'partial':
                            return
                        self.partials[future] = value
                    for callback in callbacks:
                        callback(force=update.state != 'partial')
                try:
                    with journal.scope(game_id=scope[0][0],target_lang=scope[0][1],generation=scope[1]):
                        outcome=client.translate_batch(request,on_progress=progress)
                finally:
                    call_cancelled.reset(cancellation)
                    request_reasoning.reset(reasoning)
                    transport_admitted.reset(ownership)
                    admission_priority.reset(rank)
                    admission_relevant.reset(admission)
                if not scope_valid():
                    return
                completed={}
                for index,(key,value) in enumerate(zip(batch,outcome.translations)):
                    if index in outcome.pending or index in outcome.failures:
                        continue
                    row = completed_row(key, value, outcome.style_spans.get(index,[]))
                    if row:
                        completed[key] = row
                completed = self._publish_delivery(completed, jobs, versions, scope, scope_valid, final=True)
                machine = {key:row for key,row in completed.items() if not row.get('is_manual')}
                if completed:
                    delivered = True
                    with self.lock:
                        callbacks = {callback for key in completed for _, callback in self.readers[jobs[key]].values()}
                    for callback in callbacks:
                        current = self._delivery_rows(completed, versions, scope, scope_valid)
                        if current:
                            callback(current)
                if machine:
                    host._history_observations.submit(
                        self.archive,scope,tuple(machine.values()),{key:versions[key] for key in machine},
                        request,outcome,names,storage_token)
                if (machine and story_scope[:2] == scope[0][:2] and runtime.matches(story_scope,host.config)
                        and scope_valid()):
                    try:
                        runtime.publish_ui(story_scope,[dict(row, clear_epoch=clear_epoch)
                                                        for row in machine.values()], valid=scope_valid)
                    except OSError as index_error:
                        journal.exception('translation','presentation.index_write_failed',index_error)
                if outcome.error and not submission_paused(outcome.error):
                    if error is None:
                        error = outcome.error
                    journal.exception('translation','translation.visible_interface_request_failed',outcome.error)
        if error is not None and not delivered:
            raise error

    def register(self, scope, rows, config):
        host=self.host
        (game,language,policy),epoch=scope
        cache=host.cache
        def valid():
            return ((cache.game_id,cache.target_lang)==(game,language)
                    and epoch==self.epoch and policy==host.render_policy())
        token = cache.scope_token()
        if token[:2] != (game,language) or not valid():
            return
        changed = cache.register_interfaces(items=rows, scope=token,
                                            collect_names=config.get('auto_collect_names', True))
        if changed['names'] and valid():
            host.interface_names_changed(game)
        elif changed['texts'] and valid():
            host.refresh_texts()

    def archive(self, scope, rows, versions, request, outcome, names, token):
        host=self.host
        (game,language,policy),epoch=scope
        cache=host.cache
        def valid():
            return ((cache.game_id,cache.target_lang)==(game,language)
                    and epoch==self.epoch and policy==host.render_policy()
                    and cache.scope_token()==token)
        if token[:2]!=(game,language) or not valid():
            return
        accepted=cache.accept_machine(list(rows),scope=token,expected_versions=versions,
                                      replace_machine=True,create_missing=True,valid=valid)
        if accepted and valid() and not host.closing:
            host.refresh_texts()
        if names and outcome.name_updates and valid():
            updates=checked_batch_name_updates(outcome.name_updates,request,
                {index for index,entry in enumerate(request.entries) if entry.id in accepted})
            entries, updates = names_for_archive(request, updates)
            if updates and cache.commit_names(entries,updates,names,
                    scope=token,valid=valid,collect_name_translations=request.collect_name_translations):
                host.interface_names_changed(game)
        observed = [row for row in rows if row['id'] in accepted and
                    (interface_usage(row) or 'expected_name_revision' in row)]
        if observed and valid():
            self.register(scope, observed, host.config)
