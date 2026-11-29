"""Artemis AST positions shared by live capture, scans, and lookahead."""
from __future__ import annotations

from pathlib import PurePosixPath

from .archives import resource_name
from .scripts import artemis_text, normalize_text, parse_ast, values


from renpylens_sdk.script_resources import artemis_name as script_name


class ArtemisIndex:
    def __init__(self, store, *, policy=None):
        self.prefetch_policy = policy
        self.store = store
        self.resources = {script_name(n):r for n,r in store.entries.items() if n.endswith('.ast')}
        self.scripts = {}

    def script(self, name):
        name = script_name(name)
        if name not in self.scripts:
            self.scripts[name] = parse_ast(self.resources[name].read())
        return self.scripts[name]

    def segment(self, file, block, language='ja', names=None):
        table = self.script(file)[block]
        text = table.get('text', {})
        parts = values(text.get(language, text.get('ja', {})))
        # Match getTextBlockFloat: floating annotations are rendered separately.
        floating = text.get('float', {})
        part = next((p for i,p in enumerate(parts,1) if not floating.get(i)), {})
        source = artemis_text(part)
        speaker = ''
        if parts and isinstance(parts[0], dict):
            name = values(parts[0].get('name'))
            speaker = str(name[-1] if name else '')
        character_id = f'artemis:{speaker}' if speaker else ''
        speaker = normalize_text(speaker, 'artemis', names)
        return {'source':source, 'display_text':normalize_text(source,'artemis',names),
                'who':speaker, 'character_id':character_id,
                'token_values':{'{'+k+'}':v for k,v in (names or {}).items()},
                'node_id':f'{script_name(file)}:{block}', 'block_id':block}

    def choices(self, file, block, language='ja', names=None):
        table = self.script(file)[block].get('select', {})
        return [normalize_text(str(t), 'artemis', names) for t in values(table.get(language,table.get('ja',{})))]

    def scan(self, check=lambda: None, language='ja'):
        from core.dialogue_identity import script_entry
        for file in sorted(self.resources):
            check()
            for block, table in self.script(file).items():
                check()
                if not isinstance(table, dict):
                    continue
                if 'text' in table:
                    segment = self.segment(file, block, language)
                    if segment['source']:
                        yield script_entry(dict(segment, entry_type='dialogue', speaker=segment['who']),
                                           'artemis', {'file':file, 'block':block})
                if 'select' in table:
                    for index, choice in enumerate(self.choices(file,block,language)):
                        if choice:
                            yield script_entry({'source':choice, 'entry_type':'choice', 'speaker':'',
                                   'node_id':f'{file}:{block}'}, 'artemis', {'file':file,'block':block,'choice':index})

    def lookahead(self, state, count, *, choice_index=None):
        if self.prefetch_policy is None or not self.prefetch_policy.available:
            return dict(items=[], complete=False, stop_reason='prefetch_plugin_unavailable')
        return self.prefetch_policy.engine('artemis', dict(state=state, count=count, choice_index=choice_index),
            self.store.fingerprint, self.native_resource, self.store.validate_revision)

    def native_resource(self, request):
        from renpylens_sdk.script_resources import table_encode
        if request['kind'] == 'artemis.table':
            file, key = script_name(request['file']), request['key']
            table = self.script(file) if file in self.resources else {}
            return dict(found=key in table, table=table_encode(table.get(key)))
        if request['kind'] == 'artemis.segment':
            return self.segment(request['file'], request['block'], request['language'], request['names'])
        raise ValueError('Unknown Artemis resource request')
