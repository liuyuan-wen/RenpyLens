"""Protocol v3 adapter for native script-position observers."""
from __future__ import annotations

import json
from copy import copy, deepcopy
import threading

from .archives import ResourceStore
from .artemis import ArtemisIndex, script_name
from .catsystem2 import CatSystem2Index, script_name as cat_script_name
from .frida_bridge import FridaBridge
from .scripts import decode_script, normalize_text
import hashlib
import re


CATSYSTEM_MESSAGE_PLAYER = '9ff59a808b2de6bdebff4c65534540c004d04d46360d858de842e0c65811b370'


def decode_lua_strings(value):
    if isinstance(value, str):
        return decode_script(value.encode('latin1'))
    if isinstance(value, list):
        return [decode_lua_strings(v) for v in value]
    if isinstance(value, dict):
        return {decode_lua_strings(k): decode_lua_strings(v) for k,v in value.items()}
    return value


def script_index(executable, engine, check=lambda: None):
    store=ResourceStore(executable,engine,check)
    return (ArtemisIndex if engine=='artemis' else CatSystem2Index)(store)


class NativeBridge(FridaBridge):
    def __init__(self, session_id, source_path, receive, engine, prefetch_count=10):
        super().__init__(session_id,source_path,receive)
        self.engine = engine
        self.engine_label = {'artemis':'Artemis','catsystem2':'CatSystem2'}[engine]
        self.prefetch_count = prefetch_count
        self.index = None
        self._menu_id = ''
        self._menu_context = None
        self._last_event = None
        self._scenes = {}
        self.render_check = ''
        self._runtime_resources_valid = True
        self._script_hashes = None
        self._selected_fes = None
        self.prefetch_policy = None
        from renpylens_sdk.fes_capture import FesCapture
        self.fes_capture = FesCapture()
        self._forecast_condition = threading.Condition()
        self._forecast_epoch = 0
        self._forecast_pending = None
        self._forecast_active = None
        self._forecast_worker = None
        self._forecast_stopping = False

    def start(self, exe_path, **options):
        self.index = script_index(exe_path,self.engine)
        self.index.prefetch_policy = self.prefetch_policy
        return super().start(exe_path,**options)

    def _before_detach(self):
        if self.engine in {'artemis','catsystem2'} and self._script:
            self._script.exports_sync.shutdown()

    def _source(self):
        if self.engine == 'catsystem2':
            from .detection import detect_native

            executable = self.index.store.executable
            identity = detect_native(executable)
            if identity and identity[1] == '2.6.1.74':
                if windows := self.index.legacy_message_windows():
                    return 'globalThis.RENPYLENS_CAT='+json.dumps({'legacy_message_windows':windows})+';\n'+super()._source()
            menus, flags = set(), set()
            for file in self.index.resources:
                for row in self.index.script(file).records:
                    flags.update(int(n) for n in re.findall(r'#(\d+)',row.text))
                    menu=re.match(r'fex\s+sel\s+(\S+)',row.text,re.I) if row.kind==0x30 else None
                    if menu:menus.add(cat_script_name(menu[1]))
            for m in menus: flags.update(self.index.fes(m).global_ids)
            presenting = hashlib.sha256(self.index.store.executable.read_bytes()).hexdigest() == CATSYSTEM_MESSAGE_PLAYER
            config=dict(menus={m:self.index.fes(m).local_ids for m in sorted(menus)},flags=sorted(flags),
                        message_presentation=presenting)
            source = 'globalThis.RENPYLENS_CAT='+json.dumps(config)+';\n'+super()._source()
            if presenting:
                source = self.source_path.with_name('CatSystem2Presentation.js').read_text('utf-8')+'\n'+source
            return source
        observer = self.source_path.with_name('ArtemisObserver.lua').read_text(encoding='utf8')
        observer += '\n' + self.source_path.with_name('ArtemisPresentation.lua').read_text(encoding='utf8')
        observer = '__renpylens_attach_id='+json.dumps(self.graph_id)+'\n'+observer
        return 'globalThis.RENPYLENS_OBSERVER='+json.dumps(observer)+';\n'+super()._source()

    def _envelope(self, kind, **fields):
        self._sequence += 1
        return dict(type=kind,engine=self.engine,protocol_version=3,session_id=self.session_id,
                    graph_id=self.graph_id,event_seq=self._sequence,
                    state_version=fields.pop('state_version',self._sequence),**fields)

    def _invalidate_forecast(self):
        with self._forecast_condition:
            self._forecast_epoch += 1
            self._forecast_pending = None
            self._forecast_condition.notify_all()

    def _forecast_valid(self, task):
        return (not self._closed.is_set() and not self._forecast_stopping
                and task['epoch'] == self._forecast_epoch
                and task['index'] is self.index and task['store'] is self.index.store
                and task['revision'] == task['store'].fingerprint
                and task['policy'] is self.prefetch_policy
                and task['count'] == self.prefetch_count and task['policy'].available
                and task['generation'] == getattr(self.prefetch_policy,'generation',None)
                and task['session'] == self.session_id and task['graph'] == self.graph_id
                and self._runtime_resources_valid)

    def _schedule_forecast(self, current, payload, branches=None):
        self._invalidate_forecast()
        policy = self.prefetch_policy
        if not self._runtime_resources_valid or policy is None or not self.prefetch_count or not policy.available:
            unavailable = dict(items=[],complete=False,stop_reason=(
                'runtime_resources_changed' if not self._runtime_resources_valid else 'prefetch_plugin_unavailable'))
            current['prefetch_debug'] = unavailable
            if branches is not None:
                return [current,self._envelope('branch_prefetch',node_id=current['node_id'],
                    state_version=current['state_version'],
                    branches=[dict(unavailable,**branch) for branch in branches])]
            return current
        current['prefetch_pending'] = True
        task = dict(epoch=self._forecast_epoch, index=self.index, store=self.index.store,
                    revision=self.index.store.fingerprint, policy=policy,
                    generation=getattr(policy,'generation',None), session=self.session_id,
                    graph=self.graph_id, version=current['state_version'], node=current['node_id'],
                    payload=deepcopy(payload), branches=deepcopy(branches), count=self.prefetch_count)
        with self._forecast_condition:
            if self._forecast_stopping or self._closed.is_set():
                return current
            self._forecast_pending = task
            if self._forecast_worker is None:
                self._forecast_worker = threading.Thread(target=self._forecast_loop,daemon=True,
                                                          name=f'{self.engine}-forecast')
                self._forecast_worker.start()
            self._forecast_condition.notify_all()
        return current

    def _forecast_loop(self):
        while True:
            with self._forecast_condition:
                self._forecast_condition.wait_for(lambda:self._forecast_stopping or self._forecast_pending is not None)
                if self._forecast_stopping:
                    return
                task = self._forecast_pending
                self._forecast_pending = None
                self._forecast_active = task
            try:
                if not self._forecast_valid(task):
                    continue
                # Share parsed immutable resources/caches, but freeze the policy
                # binding. A newer page must not wait for this prediction.
                view = copy(task['index'])
                view.prefetch_policy = task['policy']
                read_resource = view.native_resource

                def read(request):
                    if not self._forecast_valid(task):
                        raise ValueError('Native forecast page changed')
                    return read_resource(request)

                view.native_resource = read
                if task['branches'] is None:
                    result = dict(linear=self._forecast_prediction(task,view))
                else:
                    branches = []
                    for branch in task['branches']:
                        if not self._forecast_valid(task):
                            break
                        branches.append(dict(self._forecast_prediction(task,view,choice_index=branch['choice_index']),**branch))
                    result = dict(branches=branches)
                if self._forecast_valid(task):
                    self._messages.put(dict(type='_forecast_result',task=task,result=result))
            finally:
                with self._forecast_condition:
                    self._forecast_active = None
                    self._forecast_condition.notify_all()

    def _forecast_prediction(self, task, view, **options):
        try:
            return view.lookahead(task['payload'],task['policy'].sizes(task['count'])['lookahead'],**options) or dict(
                items=[],complete=False,stop_reason='prefetch_plugin_unavailable')
        except Exception as error:
            from core import logging as journal
            journal.emit('game','game.prefetch.unavailable',level='WARNING',error_code=type(error).__name__)
            return dict(items=[],complete=False,stop_reason='prefetch_resource_unavailable')

    def _forecast_packets(self, payload):
        task, result = payload['task'], payload['result']
        if not self._forecast_valid(task):
            return None
        try:
            task['store'].validate_revision()
        except Exception:
            self._invalidate_forecast()
            return None
        if not self._forecast_valid(task):
            return None
        fields = dict(node_id=task['node'],state_version=task['version'])
        if 'linear' in result:
            prediction = result['linear']
            return self._envelope('prefetch',**fields,prefetch=prediction['items'],prefetch_debug=prediction)
        return [self._envelope('prefetch',**fields,prefetch=[],prefetch_menu_id=task['node']),
                self._envelope('branch_prefetch',**fields,branches=result['branches'])]

    def close(self):
        self._menu_context = None
        with self._forecast_condition:
            self._forecast_stopping = True
            self._forecast_epoch += 1
            self._forecast_pending = None
            self._forecast_condition.notify_all()
        # In-flight optional work cooperatively exits at its next resource read;
        # never hold native detach waiting for a provider call to return.
        super().close()

    def _packet(self, payload):
        if payload.get('type') == 'lua_event':
            payload = decode_lua_strings(json.loads(bytes(payload['bytes']).decode('ascii')))
        kind = payload.get('type')
        if kind == '_forecast_result':
            return self._forecast_packets(payload)
        if kind in {'presentation_ready','presentation_snapshot','presentation_result'}:
            return self._envelope(kind, **{key:value for key,value in payload.items() if key!='type'})
        if kind == 'render_check':
            self.render_check = normalize_text(payload.get('text',''),self.engine)
            return None
        if kind == 'cat_fes_page' and self.engine == 'catsystem2':
            try:
                shown = bytes(payload.get('text', [])).decode('cp932')
            except (TypeError, ValueError):
                return None
            if re.search(r'\$str\d+', shown):
                return None
            source = normalize_text(shown, self.engine)
            if not source and payload.get('clear') is not True:
                return None
            return self._envelope('current', node_id=f'cat-fes/{payload["visit"]}', screen_text=True,
                current_segment={'source':source, 'display_text':source, 'screen_text':True},
                choice_segments=[], prefetch=[])
        if kind == 'script_data':
            if self._script_hashes is None:
                self._script_hashes={hashlib.sha256(r.read()).hexdigest() for r in self.index.resources.values()}
            self._runtime_resources_valid=hashlib.sha256(bytes(payload['bytes'])).hexdigest() in self._script_hashes
            if not self._runtime_resources_valid:
                self._menu_context = None
                self._invalidate_forecast()
                raise ValueError('The running Artemis script differs from the indexed resources')
            return None
        if kind == 'scene_data':
            digest=hashlib.sha256(bytes(payload['bytes'])).hexdigest()
            file=None
            if payload.get('file'):
                file=payload['file']
                file=cat_script_name(decode_script(bytes(file)) if isinstance(file,list) else file)
                scene=self.index.script(file)
                if hashlib.sha256(scene.data).hexdigest()!=digest:
                    self._menu_context = None
                    self._invalidate_forecast()
                    raise ValueError('The running CatScene differs from the indexed resources')
                self._scenes[payload['scene_id']]=file
                return None
            for name in self.index.resources:
                self.index.script(name)
                if digest in self.index.identities:break
            if digest not in self.index.identities:
                self._menu_context = None
                self._invalidate_forecast()
                raise ValueError('The running CatScene differs from the indexed resources')
            self._scenes[payload['scene_id']]=self.index.identities[digest]
            return None
        if kind == 'fes_state':
            identity=(payload['fes'],payload.get('control_visit'))
            if identity==self._selected_fes:return None
            self._cat_choices = None
            payload=dict(deepcopy(payload),type='choices')
            index, graph, session = self.index, self.graph_id, self.session_id
            revision = index.store.fingerprint
            def validate_capture():
                if self._closed.is_set() or self.index is not index or self.graph_id != graph or self.session_id != session:
                    raise ValueError('FES capture session changed')
                index.store.validate_revision()
                if index.store.fingerprint != revision:
                    raise ValueError('FES capture resources changed')
            validate_capture()
            fes=index.fes(payload['fes'])
            if self.fes_capture is None:
                raise RuntimeError('Base FES capture service is unavailable')
            buttons=payload.get('buttons',[])
            facts=self.fes_capture.classify(fes.snapshot(), buttons, payload.get('variables',{}),
                                           payload.get('local_variables'), revision, validate_capture)
            choices=[]
            for button, fact in zip(buttons, facts):
                # System-menu buttons return to FES; only proven exits select a
                # CST route. Image buttons legitimately have no text caption.
                if fact['classification'] == 'story':
                    choices.append(dict(button,index=len(choices),text=button.get('text','')))
            if not choices:
                self._invalidate_forecast()
                self._menu_id = ''
                self._menu_context = None
                return None
            payload['choices']=choices
            self._cat_choices=payload
            kind='choices'
        elif kind == 'fes_selected':
            menu=getattr(self,'_cat_choices',None)
            if not menu:return None
            if (cat_script_name(payload.get('fes',menu['fes'])) != cat_script_name(menu['fes'])
                    or payload.get('control_visit',menu.get('control_visit')) != menu.get('control_visit')
                    or self._selected_fes == (menu['fes'],menu.get('control_visit'))):
                return None
            selected=next((c for c in menu['choices'] if c['button']==payload['button'] and c['object_index']==payload['object_index']),None)
            if selected is None:return None
            self._selected_fes=(menu['fes'],menu.get('control_visit'))
            payload=dict(menu,type='menu_selected',choice_index=selected['index'])
            kind='menu_selected'
        if kind in {'hook_ready','bridge_error'}:
            return self._envelope(kind,**({'message':payload['message']} if kind=='bridge_error' else {}))
        if kind == 'position_reset':
            self._invalidate_forecast()
            self._last_event = None
            self._menu_id = ''
            self._menu_context = None
            self._cat_choices = None
            self._selected_fes = None
            return self._envelope('route_invalidated')
        if kind not in {'dialogue','choices','menu_selected'}:
            return None
        if self.engine == 'catsystem2':
            payload = dict(payload)
            payload['file']=payload.get('file') or self._scenes.get(payload.get('scene_id'))
            if 'stack' in payload:
                frames=[]
                for frame in payload['stack']:
                    file=frame.get('file') or self._scenes.get(frame.get('scene_id'))
                    if isinstance(file,list):file=decode_script(bytes(file))
                    if not file:
                        payload['stack_known']=False
                        frames=[]
                        break
                    frames.append([cat_script_name(file),frame['record']])
                payload['stack']=frames
            for key in ('text','speaker','file'):
                if isinstance(payload.get(key),list): payload[key]=decode_script(bytes(payload[key]))
            payload['names']={k:decode_script(bytes(v)) if isinstance(v,list) else v for k,v in payload.get('names',{}).items()}
        file,block = payload.get('file'),payload.get('block')
        if not file or block is None:
            return None
        name=(script_name if self.engine=='artemis' else cat_script_name)(file)
        node = f'{name}:{block}'
        if kind == 'menu_selected':
            self._invalidate_forecast()
            context = self._menu_context
            choice_index = int(payload['choice_index'])
            selected = self._envelope('menu_selected',node_id=self._menu_id or node,
                                      choice_index=choice_index)
            if context and context['position'] == node:
                choice = next((item for item in context['choices']
                               if item['choice_index'] == choice_index), None)
                if choice is not None:
                    selected['choice_segment'] = deepcopy(choice)
            self._menu_id=''
            self._menu_context = None
            return selected
        identity = (kind,file,block,payload.get('count'),payload.get('visit'))
        if identity == self._last_event:
            return None
        self._last_event=identity
        self._menu_context = None
        language,names = payload.get('language','ja'),payload.get('names',{})
        segment = self.index.segment(file,block,language,names)
        if kind=='dialogue':
            self._menu_id = ''
            display=normalize_text(payload.get('text',''),self.engine,names)
            if not display:
                return None
            # Runtime data wins if a game generates text instead of displaying
            # the indexed AST value. Position still remains authoritative.
            if display != segment['display_text']:
                segment['source']=display
                segment['token_values']={}
            segment['display_text']=display
            segment['who']=normalize_text(payload.get('speaker') or '',self.engine,names)
            if not segment['character_id']:
                segment['character_id']=f'{self.engine}:{segment["who"]}' if segment['who'] else ''
            current = self._envelope('current',node_id=node,block_id=block,current_segment=segment,
                                  **{'location':{'resource':name,'position':block}, **self.dialogue_metadata(payload)},
                                  choice_segments=[],prefetch=[])
            return self._schedule_forecast(current,payload)
        self._menu_id=node+':'+str(payload.get('visit',self._sequence))
        node=self._menu_id
        indexed=self.index.choices(file,block,language,names)
        choices=[]
        branches=[]
        for choice in payload.get('choices',[]):
            i=int(choice['index'])
            raw_text=choice.get('text') or ''
            text=normalize_text(raw_text,self.engine,names)
            # Whitespace can be an intentional native button caption. Keep
            # its source and original index rather than inventing a label.
            if raw_text and not raw_text.strip():
                text=raw_text
            source=text
            source=indexed[i] if i<len(indexed) and indexed[i]==text else text
            if text:
                choices.append({'source':source,'display_text':text,'choice_index':i,'node_id':node,
                                'edge_id':f'{node}:{i}'})
            if not choice.get('disabled'):
                branches.append(dict(choice_index=i,choice=source,edge_id=f'{node}:{i}'))
        current = self._envelope('current',node_id=node,block_id=block,current_segment={},
                               **{'location':{'resource':name,'position':block}, **self.dialogue_metadata(payload)},
                               choice_segments=choices,menu_active=True,prefetch=[])
        self._menu_context = {'position':f'{name}:{block}', 'choices':deepcopy(choices)}
        return self._schedule_forecast(current,payload,branches)
