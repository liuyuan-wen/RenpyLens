"""CatScene input blocks shared by capture, scan, and conservative lookahead."""
from pathlib import PurePosixPath
import hashlib
import re

from .archives import resource_name
from .scripts import normalize_text, parse_cst
from .fes import parse_fes


from renpylens_sdk.script_resources import cat_name as script_name


class CatSystem2Index:
    def __init__(self, store, *, policy=None):
        self.prefetch_policy = policy
        self.store = store
        self.resources = {script_name(n):r for n,r in store.entries.items() if n.endswith('.cst')}
        self.scripts = {}
        self.identities = {}
        self.fes_resources = {script_name(n):r for n,r in store.entries.items() if n.endswith('.fes')}
        self.fes_scripts = {}

    def fes(self, name):
        name=script_name(name)
        if name not in self.fes_scripts:
            self.fes_scripts[name]=parse_fes(self.fes_resources[name].read())
        return self.fes_scripts[name]

    def legacy_message_windows(self):
        windows = []
        for name in self.fes_resources:
            if not re.fullmatch(r'meswnd(?:_[a-z0-9]+)?', name):
                continue
            labels = self.fes(name).snapshot()['labels']
            if (labels.get('MES_SETSTRING') == ['str apend $str1000']
                    and labels.get('MES_ISDRAW') == ['str isdraw']
                    and 'str clear' in labels.get('MES_CLEAR', [])):
                windows.append(name)
        return windows

    def script(self, name):
        name = script_name(name)
        if name not in self.scripts:
            scene = self.scripts[name] = parse_cst(self.resources[name].read())
            self.identities[hashlib.sha256(scene.data).hexdigest()] = name
        return self.scripts[name]

    def segment(self, file, block, language='ja', names=None):
        block = int(block)
        scene = self.script(file)
        size,first = scene.inputs[block]
        rows = scene.records[first:first+size]
        speaker, texts = '', []
        for row in rows:
            if row.kind == 0x21: speaker = row.text
            elif row.kind == 0x20: texts.append(row.text)
        source = normalize_text(''.join(texts),'catsystem2')
        identity, separator, caption = speaker.partition('＠')
        speaker = normalize_text(caption if separator else identity,'catsystem2',names)
        identity = normalize_text(identity,'catsystem2',names)
        return {'source':source,'display_text':normalize_text(source,'catsystem2',names),
                'who':speaker,'character_id':f'catsystem2:{identity}' if identity else '',
                'node_id':f'{script_name(file)}:{block}','block_id':str(block),
                'token_values':{'⟦RL_CST_STR_'+str(k).removeprefix('str')+'⟧':v for k,v in (names or {}).items()}}

    def scan(self, check=lambda: None, language='ja'):
        from core.dialogue_identity import script_entry
        for file in sorted(self.resources):
            check()
            for block in range(len(self.script(file).inputs)):
                check()
                segment = self.segment(file,block,language)
                if segment['source']:
                    yield script_entry(dict(segment,entry_type='dialogue',speaker=segment['who']),
                                       'catsystem2', {'file':file,'block':block})

    def choices(self, file, block, language='ja', names=None):
        return []

    def lookahead(self, state, count, *, choice_index=None):
        if self.prefetch_policy is None or not self.prefetch_policy.available:
            return dict(items=[], complete=False, stop_reason='prefetch_plugin_unavailable')
        return self.prefetch_policy.engine('catsystem2', dict(state=state, count=count, choice_index=choice_index),
            self.store.fingerprint, self.native_resource, self.store.validate_revision)

    def native_resource(self, request):
        from dataclasses import asdict
        kind = request['kind']
        if kind == 'cat.resources': return list(self.resources)
        if kind == 'cat.fes':
            script = self.fes(request['file'])
            return dict(macros=script.macros, labels=script.labels, subcommands=script.subcommands)
        file = script_name(request['file'])
        if file not in self.resources: raise ValueError('Unknown CatScene resource')
        scene = self.script(file)
        if kind == 'cat.meta': return dict(records=len(scene.records))
        if kind == 'cat.records':
            start = int(request['start'])
            if start < 0: raise ValueError('Invalid CatScene range')
            return [asdict(row) for row in scene.records[start:start+256]]
        if kind == 'cat.input': return scene.inputs[int(request['block'])]
        if kind == 'cat.segment':
            return self.segment(file, request['block'], request['language'], request['names'])
        raise ValueError('Unknown CatScene resource request')
