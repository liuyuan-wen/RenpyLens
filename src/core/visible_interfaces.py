"""Resolve visible typed controls from published inputs and archive separately."""
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from contextvars import copy_context
from dataclasses import asdict
from threading import Lock
import re

from characters import character_context
from core import logging as journal
from core.game_submission import game_submission_allowed, submission_paused
from core.interface_translation import (
    _foreground_interface_value, _interface_request_policy, _names_stamp, interface_registrations,
    typed_bindings, typed_local_value,
)
from core.interface_names import InterfaceNames, interface_usage, untranslated_name_echo
from core.presentation_text import resolve_template
from core.interface_localization import ui_name_labels
from renpylens_sdk.names import checked_batch_name_updates
from renpylens_sdk.translation_quality import validate_translation
from renpylens_sdk.translation_types import BatchRequest, TranslationHistoryEntry
from renpylens_sdk.interface_text import has_interface_text
from renpylens_semantics.text_markup import translation_ranges
from renpylens_semantics.render_pack import localize_ui_values, shared_ui_key, ui_values
from request_policy import RequestOptions
from translator import create_translator


class VisibleInterfaces:
    def __init__(self, host):
        self.host = host
        self.runtime_story = None
        self.view = None
        self.lock = Lock()
        self.results = OrderedDict()
        self.inflight = {}
        self.alignments = OrderedDict()
        self.alignment_jobs = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ui-text-alignment')

    def close(self):
        self.alignment_jobs.shutdown(wait=False,cancel_futures=True)

    def export_alignments(self, scope, units):
        with self.lock:
            results = tuple(self.alignments.items())
        by_entry = {}
        for (key,identity,version,value,_),spans in results:
            if key==scope and spans:
                by_entry.setdefault((identity,version,value),[]).extend(spans)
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
        if key in self.alignments or self.host.closing:
            return
        self.alignments[key]=None
        while len(self.alignments)>256:
            self.alignments.popitem(last=False)
        self.alignment_jobs.submit(copy_context().run,self._align,key,row,ranges,game,config)

    def _align(self, key, row, ranges, game, config):
        scope,identity,version,value,wanted=key
        view=self.view
        if self.host.closing or not view or view[0]!=scope:
            return
        request=BatchRequest.from_texts([row['source']],source_lang=config['source_lang'],
            target_lang=config['target_lang'],game_title=game['title'],ids=[identity],
            typographies=[{'spans':ranges}],history=[TranslationHistoryEntry(row['source'],value)],
            collect_name_translations=False)
        try:
            if not game_submission_allowed():
                return
            client=create_translator(config['translation_engine'],config,
                options=RequestOptions(batch_service=self.host.batch_service,admission=self.host.admission,
                                       purpose='interface',priority='background'))
            try:
                result=client.translate_batch(request)
            finally:
                client.close()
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
            if not self.host.closing:
                self.host.refresh_texts()
        except Exception as error:
            if not submission_paused(error):
                journal.exception('translation','translation.ui_alignment_failed',error,entry_id=identity)
        finally:
            if not game_submission_allowed():
                with self.lock:
                    if self.alignments.get(key) is None:
                        self.alignments.pop(key,None)

    def publish(self, scope, rows, profiles, name_snapshot, units=()):
        saved = {key:row for key,row in rows.items() if row['entry_type']=='interface'}
        for unit in units:
            if unit['role']=='shared_ui':
                identity = unit['entry_id']
                saved[identity] = {**saved.get(identity,{}), **unit, 'entry_type':'interface'}
        self.view = scope, saved, profiles, name_snapshot
        runtime = self.runtime_story
        config = self.host.config
        story_scope = runtime.scope(config) if runtime else ()
        if story_scope[:2] == scope[:2] and not config.get('keep_original_names', True):
            names = InterfaceNames(profiles)
            echoes = [row for row in saved.values() if not row.get('is_manual') and not interface_usage(row)
                      and row['source'] == row.get('translation') and untranslated_name_echo(
                          row['source'], row['translation'], names.association(row).get('linked'), config)]
            if echoes:
                try:
                    runtime.discard_ui_echoes(story_scope, echoes)
                except OSError as error:
                    journal.exception('translation','presentation.index_write_failed',error)

    def refresh_profiles(self, scope, profiles, name_snapshot):
        view = self.view
        if view and view[0]==scope:
            self.view = scope, view[1], profiles, name_snapshot

    def translate_lines(self, game, config, entries, valid, *, resolve, cached_only=False):
        """Use the same requests for plain screen bodies and typed controls."""
        if not resolve:
            return None
        pieces = {}
        controls = []
        for entry in entries:
            parts = re.split(r'(\r\n|\r|\n)',entry['source'])
            bound = []
            values = entry.get('token_values') or {}
            for part in parts:
                if not has_interface_text(part):
                    bound.append((part,None))
                    continue
                source = resolve_template(part.strip(),values)
                key = str(len(controls))
                controls.append(dict(key=key,source=source,purpose='other_ui',context_key=''))
                bound.append((part,key))
            pieces[entry['id']] = bound
        translations = self.translate(game,config,controls,valid,cached_only=cached_only)
        if translations is None:
            return None
        return {identity:''.join(part if key is None else
                part[:len(part)-len(part.lstrip())]+translations[key]+part[len(part.rstrip()):]
                for part,key in bound) if all(key is None or key in translations for _,key in bound) else ''
                for identity,bound in pieces.items()}

    def translate(self, game, config, entries, valid, *, cached_only=False, foreground_pages=(), on_ready=None,
                  on_format=None):
        view = self.view
        game_id, language = game['cache_id'], config['target_lang']
        view_scope = game_id,language,self.host.render_policy()
        runtime = self.runtime_story
        story_scope = runtime.scope(config) if runtime else ()
        if not valid():
            return None
        if view is None or view[0] != view_scope:
            if story_scope[:2] != (game_id,language):
                return None
            view = view_scope, {}, (), None
        saved, profiles, names = view[1:]
        catalog = InterfaceNames(profiles)
        rows, bindings, examples = typed_bindings(game_id, entries)
        if story_scope[:2] == (game_id,language):
            index = runtime.index(story_scope)
            saved = dict(saved)
            for identity,row in rows.items():
                if interface_usage(row) or 'ui_name_ref' in saved.get(identity, {}):
                    continue
                record = index.interface([row['source'],row['number_structure']])
                if record and (record.get('is_manual') or not saved.get(identity,{}).get('is_manual')):
                    saved[identity] = dict(record,id=identity)
        labels = ui_name_labels(config, profiles)
        if labels:
            for index, (entry, identity, tokens) in enumerate(bindings):
                if tokens and rows[identity]['number_structure'][0].startswith('variable:'):
                    _, structure, values = shared_ui_key(entry['source'], entry.get('template'))
                    values = localize_ui_values(entry.get('template'), structure, values, labels)
                    bindings[index] = (entry, identity, ui_values(structure, values))
        contexts = dict(zip(rows,character_context(profiles, list(rows.values()))))
        for identity, context in contexts.items():
            context.update({key:rows[identity][key] for key in ('purpose','context_key','template','disambiguation')})
        scope = (view[0], self.host.branch_cache_epoch)
        new, waiting, values, local = {}, {}, {}, {}
        with self.lock:
            def lookup(identity):
                row = saved.get(identity)
                return row if row and (row['is_manual'] or 'ui_name_ref' in row) else self.results.get((scope,identity),row)
            for entry, identity, tokens in bindings:
                value=typed_local_value(entry,rows[identity],game_id,config,contexts[identity],lookup,names=catalog)
                if value is None and entry['purpose']=='other_ui' and not interface_usage(entry):
                    value=_foreground_interface_value(None,entry['source'],foreground_pages,
                        name_stamp=_names_stamp(config),game_id=game_id,lookup=lookup)
                if value is not None:
                    values[entry['key']]=resolve_template(value,tokens)
                    if not cached_only and identity not in saved:
                        local[identity] = value
                    stored=lookup(identity)
                    if stored and stored['translation']==value and not tokens and not cached_only:
                        ranges=translation_ranges(entry.get('template',entry['source']),rows[identity]['source'])
                        if ranges:
                            self.align_cached(view[0],stored,ranges,game,config)
                elif not cached_only:
                    address=(scope,identity)
                    future=self.inflight.get(address)
                    if future is None:
                        future=self.inflight[address]=Future()
                        new[identity]=future
                    waiting[identity]=future
        if cached_only:
            return values if valid() else {}
        if valid() and local:
            registration = interface_registrations(rows, bindings, catalog, saved.get, config,
                                                    lambda _, identity: local[identity], local)
            self.host._history_observations.submit(self.register, scope, registration, config)

        def ready(completed):
            if (on_ready or on_format) and valid():
                resolved={entry['key']:resolve_template(completed[key]['translation'],tokens)
                          for entry,key,tokens in bindings if key in completed}
                if on_format:
                    on_format(resolved,{entry['key']:completed[key].get('style_spans',[])
                                        for entry,key,tokens in bindings if key in completed and not tokens})
                else:
                    on_ready(resolved)

        try:
            if new:
                self.request(game,config,scope,rows,saved,contexts,examples,names,new,valid,ready,
                             story_scope,catalog)
        finally:
            with self.lock:
                for identity,future in new.items():
                    self.inflight.pop((scope,identity),None)
                    if not future.done():
                        future.set_result(None)
        completed = {}
        for identity,future in waiting.items():
            while valid():
                try:
                    if row:=future.result(timeout=.05):
                        completed[identity]=row
                    break
                except TimeoutError:
                    continue
        shared = {key:row for key,row in completed.items() if key not in new}
        if shared:
            ready(shared)
        values.update({entry['key']:resolve_template(completed[key]['translation'],tokens)
                       for entry,key,tokens in bindings if key in completed})
        return values if valid() else {}

    def request(self, game, config, scope, rows, saved, contexts, examples, names, jobs, valid, ready,
                story_scope=(), catalog=None):
        host=self.host
        client=create_translator(config['translation_engine'],config,
            options=RequestOptions(batch_service=host.batch_service,admission=host.admission,
                                   purpose='interface',priority='foreground'))
        try:
            ids=list(jobs)
            for offset in range(0,len(ids),20):
                if not valid() or not game_submission_allowed():
                    break
                batch=ids[offset:offset+20]
                request=_interface_request_policy(BatchRequest.from_texts(
                    [rows[key]['source'] for key in batch],ids=batch,source_lang=config['source_lang'],
                    target_lang=config['target_lang'],game_title=game['title'],
                    characters=[contexts[key] for key in batch],token_values=[examples[key] for key in batch],
                     typographies=[rows[key].get('typography',{}) for key in batch],
                    collect_name_translations=False),config)
                journal.emit('translation','translation.visible_interface_request',count=len(batch))
                outcome=client.translate_batch(request)
                completed={}
                values = outcome.translations if submission_paused(outcome.error) else outcome.require_values()
                for index,(key,value) in enumerate(zip(batch,values)):
                    checked=validate_translation(rows[key]['source'],value)
                    if checked.valid:
                        name = catalog.association(saved.get(key) or rows[key]).get('linked') if catalog else None
                        if untranslated_name_echo(rows[key]['source'], checked.text, name, config):
                            continue
                        completed[key]={**rows[key],'translation':checked.text,'is_manual':False,
                                        'style_spans':outcome.style_spans.get(index,[]),
                                        'interface_names_checked':_names_stamp(config)}
                        if name:
                            completed[key]['expected_name_revision'] = name['revision']
                            completed[key]['keep_source_name'] = bool(config.get('keep_original_names', True)
                                and name['entity_type']=='person')
                with self.lock:
                    latest = self.view
                    manual = {}
                    for key,row in completed.items():
                        published = latest[1].get(key) if latest and latest[0]==scope[0] else None
                        if published and published.get('is_manual'):
                            manual[key]=published
                            jobs[key].set_result(published)
                            continue
                        self.results[(scope,key)]=row
                        self.results.move_to_end((scope,key))
                        jobs[key].set_result(row)
                    while len(self.results)>4096:
                        self.results.popitem(last=False)
                machine = {key:row for key,row in completed.items() if key not in manual}
                if machine:
                    versions={key:saved.get(key,{}).get('version') for key in machine}
                    host._history_observations.submit(
                        self.archive,scope,tuple(machine.values()),versions,request,outcome,names)
                if completed:
                    ready({**completed,**manual})
                runtime = self.runtime_story
                if (machine and story_scope[:2] == scope[0][:2] and runtime.matches(story_scope,host.config)
                        and scope[1]==host.branch_cache_epoch):
                    try:
                        runtime.publish_ui(story_scope,machine.values())
                    except OSError as error:
                        journal.exception('translation','presentation.index_write_failed',error)
        finally:
            client.close()

    def register(self, scope, rows, config):
        host=self.host
        (game,language,policy),epoch=scope
        cache=host.cache
        def valid():
            return (not host.closing and (cache.game_id,cache.target_lang)==(game,language)
                    and epoch==host.branch_cache_epoch and policy==host.render_policy())
        token = cache.scope_token()
        if token[:2] != (game,language) or not valid():
            return
        changed = cache.register_interfaces(items=rows, scope=token,
                                            collect_names=config.get('auto_collect_names', True))
        if changed['names'] and valid():
            host.interface_names_changed(game)
        elif changed['texts'] and valid():
            host.refresh_texts()

    def archive(self, scope, rows, versions, request, outcome, names):
        host=self.host
        (game,language,policy),epoch=scope
        cache=host.cache
        def valid():
            return (not host.closing and (cache.game_id,cache.target_lang)==(game,language)
                    and epoch==host.branch_cache_epoch and policy==host.render_policy())
        if not valid():
            return
        token=cache.scope_token()
        if token[:2]!=(game,language) or not valid():
            return
        accepted=cache.accept_machine(list(rows),scope=token,expected_versions=versions,
                                      replace_machine=True,create_missing=True,valid=valid)
        if accepted and valid():
            host.refresh_texts()
        if names and outcome.name_updates and valid():
            updates=checked_batch_name_updates(outcome.name_updates,request,
                {index for index,entry in enumerate(request.entries) if entry.id in accepted})
            if updates and cache.commit_names([asdict(entry) for entry in request.entries],updates,names,
                    scope=token,valid=valid,collect_name_translations=request.collect_name_translations):
                host.interface_names_changed(game)
        observed = [row for row in rows if row['id'] in accepted and
                    (interface_usage(row) or 'expected_name_revision' in row)]
        if observed and valid():
            self.register(scope, observed, host.config)
