"""Static plugin development helpers. Plugin modules are never imported."""
import ast
import json
from pathlib import Path
import re
from copy import deepcopy
from .contracts import check_service, check_schema, validate
from .authoring_services import SERVICES, EVENTS
from .authoring import manifest_schema
from .versions import version_matches


def validate_manifest(data):
    return _validate_manifest(data, schema=manifest_schema(), services=SERVICES, events=EVENTS)


def _validate_manifest(data, *, schema, services, events):
    data = deepcopy(data)
    if isinstance(data,dict) and 'api_version' in data:
        raise ValueError('Legacy plugin manifest: remove api_version and use requires_host for host compatibility. See the bundled Plugin SDK Guide.')
    spec = schema
    validate(data, spec['$defs']['PluginManifest'], spec['$defs'])
    pattern = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
    if not pattern.fullmatch(data['id']) or data['id'].startswith(('renpylens.','kernel.')):
        raise ValueError('Invalid or reserved plugin ID')
    if data.get('runtime',{}).get('kind','python') == 'python':
        parts = data.get('entrypoint','').split(':')
        if len(parts) != 2 or not all(part.isidentifier() for part in parts[0].split('.')) or not parts[1].isidentifier():
            raise ValueError('Python plugins require entrypoint: module:Class')
    if data.get('requires_host'):version_matches('1.0.0',data['requires_host'])
    for name,constraint in {**data.get('services',{}).get('optional_requires',{}),**data.get('services',{}).get('requires',{})}.items():
        if not pattern.fullmatch(name):raise ValueError('Invalid dependency ID: '+name)
        version_matches('1.0.0',constraint)
    for name, contract in data.get('services',{}).get('provides',{}).items():
        if name.startswith('kernel.') or not pattern.fullmatch(name): raise ValueError('Invalid service ID: '+name)
        if name in services:
            if contract and contract != services[name]: raise ValueError('Use the canonical contract for '+name)
        else:
            if '.' not in name: raise ValueError('Custom services require a namespace')
            check_service(contract)
    for name, schema in data.get('events',{}).items():
        if name in events:
            if schema and schema != events[name]: raise ValueError('Use the canonical event contract for '+name)
        else:
            if not any(name.startswith(prefix+'.') for prefix in (data['id'],*data.get('services',{}).get('provides',{}))):
                raise ValueError('Custom events require the plugin or service namespace')
            check_schema(schema)
    for group in ('commands','settings','translators'):
        ids = [row['id'] for row in data.get(group,[])]
        if len(ids)!=len(set(ids)) or any(not pattern.fullmatch(key) for key in ids): raise ValueError('Invalid or duplicate '+group+' ID')
    from .ui import default_value, validate_value, validate_page
    def unique(rows,label):
        ids=[row['id'] for row in rows]
        if len(ids)!=len(set(ids)) or any(not pattern.fullmatch(key) for key in ids):raise ValueError('Invalid or duplicate '+label+' ID')
    settings,commands,ui=data.get('settings',[]),data.get('commands',[]),data.get('ui',{})
    for field in settings:
        field['default']=default_value(field);validate_value(field,field['default'])
    for command in commands:
        unique(command.get('inputs',[]),'command input')
        for field in command.get('inputs',[]):
            if 'default' in field:validate_value(field,field['default'])
    unique([row for kind in ('pages','windows','panels') for row in ui.get(kind,[])],'UI interface')
    for kind in ('pages','panels'):
        for page in ui.get(kind,[]):validate_page(page,settings,commands)
    for kind in ('shortcuts','settings','home_actions'):unique(ui.get(kind,[]),kind)
    for kind in ('actions','sections'):unique(ui.get(kind,[]),kind)
    for row in ui.get('actions',[]):
        if bool(row.get('command')) == bool(row.get('window')):raise ValueError('An action references exactly one command or window')
        if row.get('command') and row['command'] not in {c['id'] for c in commands}:raise ValueError('Unknown action command')
        if row.get('window') and row['window'] not in {w['id'] for w in ui.get('windows',[])}:raise ValueError('Unknown action window')
    for row in ui.get('sections',[]):
        if row['panel'] not in {p['id'] for p in ui.get('panels',[])}:raise ValueError('Unknown section panel')
    if 'game_settings_schema' in data:check_schema(data['game_settings_schema'])
    for row in [*ui.get('actions',[]),*ui.get('home_actions',[])]:
        if 'state' in row:
            field=row['state']['game_setting']
            if data.get('game_settings_schema',{}).get('properties',{}).get(field,{}).get('type') != 'boolean':
                raise ValueError('Action state requires a boolean game setting: '+field)
    unique(data.get('game_extensions',[]),'game extension')
    windows = {row['id'] for row in ui.get('windows',[])}
    if any(row['window'] not in windows for row in ui.get('home_actions',[])):
        raise ValueError('Unknown home action window')
    command_ids={row['id'] for row in commands}
    for row in [*ui.get('toolbar',[]),*ui.get('shortcuts',[])]:
        if row['command'] not in command_ids:raise ValueError('Unknown UI command')
    for row in ui.get('settings',[]):
        targets = [key for key in ('fields','panel','window') if key in row]
        if len(targets) != 1: raise ValueError('Settings reference exactly one of fields, panel or window')
        if 'fields' in row:
            if not row['fields'] or len(row['fields']) != len(set(row['fields'])): raise ValueError('Settings fields must be nonempty and unique')
            if set(row['fields'])-{field['id'] for field in settings}:raise ValueError('Unknown settings field')
        for key, kind in (('panel','panels'),('window','windows')):
            if key in row and row[key] not in {item['id'] for item in ui.get(kind,[])}:
                raise ValueError('Unknown settings '+key)


def check_plugin(root):
    return _check_plugin(root, schema=manifest_schema(), services=SERVICES, events=EVENTS)


def _check_plugin(root, *, schema, services, events):
    root = Path(root).resolve()
    data = json.loads((root/'plugin.json').read_text(encoding='utf-8'))
    _validate_manifest(data, schema=schema, services=services, events=events)
    from .game_extensions import extension_resources
    for extension in data.get('game_extensions',[]):extension_resources(root,extension)
    def resource(relative):
        target=(root/relative).resolve()
        if not target.is_relative_to(root) or not target.is_file(): raise ValueError('Missing or invalid resource: '+relative)
        return target
    if data.get('runtime',{}).get('kind','python')=='python':
        module, cls = data['entrypoint'].split(':')
        if not all(part.isidentifier() for part in module.split('.')) or not cls.isidentifier(): raise ValueError('entrypoint must be module:Class')
        base=root.joinpath(*module.split('.'))
        path=base.with_suffix('.py')
        if not path.is_file() and (base/'__init__.py').is_file():path=base/'__init__.py'
        if path.is_file():
            tree=ast.parse(path.read_text(encoding='utf-8'))
            symbols={node.name for node in tree.body if isinstance(node,(ast.ClassDef,ast.FunctionDef))}
            symbols.update(alias.asname or alias.name for node in tree.body if isinstance(node,ast.ImportFrom) for alias in node.names)
            if cls not in symbols: raise ValueError('Entrypoint class is missing')
        elif not any(path.is_file() for suffix in ('.pyd','.so') for path in [base.with_suffix(suffix),*base.parent.glob(base.name+'.*'+suffix)]):
            raise ValueError('Entrypoint module is missing')
    else:
        for target in data['runtime'].get('targets',{}).values(): resource(target['path'])
    for kind in ('pages','windows','panels'):
        for page in data.get('ui',{}).get(kind,[]):
            if 'entry' in page: resource(page['entry'])
    for source in root.rglob('*.py'):
        if not {'vendor','node_modules','.venv','venv','__pycache__'}.intersection(source.relative_to(root).parts):
            ast.parse(source.read_text(encoding='utf-8'),filename=str(source))
    from .codegen import plugin_python, plugin_typescript
    for name,generate in (('services_generated.py',plugin_python),('services.d.ts',plugin_typescript)):
        for generated in root.rglob(name):
            if 'vendor' in generated.parts or 'node_modules' in generated.parts:continue
            if generated.read_text(encoding='utf-8')!=generate(data):
                raise ValueError('Outdated generated services: '+str(generated.relative_to(root)))
    return data


def create_plugin(root, plugin_id, template, *, service=None):
    root=Path(root)
    if root.exists(): raise ValueError('Target directory already exists')
    manifest={'id':plugin_id,'name':plugin_id,'version':'1.0.0','entrypoint':'plugin:Plugin',
              'requires_host':'>=2.0.0,<3.0.0'}
    if service and (template!='service' or service not in SERVICES):raise ValueError('--service requires the service template and a public contract ID')
    if template=='service':
        if service:
            if service.startswith('kernel.'):raise ValueError('Kernel services cannot be provided by an external plugin')
            methods=SERVICES[service]['methods']
            manifest['services']={'provides':{service:{}}}
            source="class Plugin:\n    def activate(self, context):\n        self.context = context\n        context.provide("+repr(service)+", {"+','.join(repr(name)+': self.'+name.replace('.','_') for name in methods)+"})\n"
            for name in methods:
                source+="\n    def "+name.replace('.','_')+"(self, params):\n        raise NotImplementedError("+repr('Implement '+service+'.'+name)+")\n"
        else:
            manifest['services']={'provides':{plugin_id+'.service':{'version':'1.0.0','methods':{'run':{'params':{'type':'object'},'result':{'type':'object'}}}}}}
            source="class Plugin:\n    def activate(self, context):\n        context.provide(context.plugin_id+'.service', {'run':lambda params: {'done':True}})\n"
    elif template=='background':
        manifest['subscribes']=['session.text']
        source = """class Plugin:
    def activate(self, context):
        self.processed = []
        self.seen = set()
        context.session.subscribe_text(self.on_text)

    def on_text(self, text):
        key = (text['game_id'], text['session_id'], text['display_id'], text['target_lang'])
        if text['state'] == 'complete' and key not in self.seen:
            self.seen.add(key)
            self.processed.append(text['source'])
"""
    elif template=='translator':
        manifest['translators']=[{'id':'main','name':'My translator'}]
        source="from renpylens_sdk import TranslationResult\n\nclass Plugin:\n    def translate_batch(self, entries, context):\n        return [TranslationResult(entry.id, entry.source) for entry in entries]\n"
    else:
        manifest['commands']=[{'id':'run','name':'Run','scope':'text' if template=='text' else 'application'}]
        manifest['ui']={'actions':[{'id':'run','name':'Run','placement':'texts' if template=='text' else 'home','command':'run'}]}
        source="class Plugin:\n    def run(self, command_id, context):\n        context.check_cancelled()\n        context.progress(1, 1, 'Done')\n        return {'done': True}\n"
    if template=='web':
        manifest['ui']={**manifest.get('ui',{}),'pages':[{'id':'main','name':'My page','entry':'panel/index.html','capabilities':['commands.run']}]}
    if template == 'text':
        manifest['services'] = {'requires': {'workbench': '>=1.0.0'}}
        source = """class Plugin:
    def run(self, command_id, context):
        context.check_cancelled()
        selected = [entry.source for batch in context.texts.iter_entries('current') for entry in batch]
        context.progress(len(selected), len(selected), 'Done')
        return {'texts': selected}
"""
    validate_manifest(manifest)
    root.mkdir(parents=True)
    (root/'plugin.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (root/'plugin.py').write_text(source,encoding='utf-8')
    from .codegen import plugin_python,plugin_typescript
    (root/'services_generated.py').write_text(plugin_python(manifest),encoding='utf-8')
    (root/'services.d.ts').write_text(plugin_typescript(manifest),encoding='utf-8')
    if template=='web':
        import shutil
        panel=root/'panel';panel.mkdir()
        shutil.copytree(Path(__file__).with_name('templates')/'web',panel,dirs_exist_ok=True)
    behavior = """        context = self.context()
        plugin = self.activate(context)
"""
    if template in ('application', 'command', 'web'):
        behavior += """        self.assertEqual(plugin.run('run', context), {'done': True})
        self.assertEqual(context.progress_updates[-1]['done'], 1)
        context.signal.set()
        from renpylens_sdk import PluginCancelled
        with self.assertRaises(PluginCancelled): plugin.run('run', context)
"""
    elif template == 'background':
        behavior += """        from renpylens_sdk.scenarios import dialogue_stream, dialogue_refresh, repeated_dialogue, session_change, language_change
        for scenario in (dialogue_stream, dialogue_refresh, repeated_dialogue, session_change, language_change):
            plugin.seen.clear(); plugin.processed.clear()
            for payload in scenario(): context.event('session.text', payload)
            self.assertEqual(len(plugin.processed), 1 if scenario in (dialogue_stream, dialogue_refresh) else 2)
"""
    elif template == 'translator':
        behavior += """        from renpylens_sdk import TextEntry
        entries = [TextEntry('first', 'Same text'), TextEntry('second', 'Same text')]
        result = plugin.translate_batch(entries, context)
        self.assertEqual([(r.id, r.translation) for r in result], [(e.id, e.source) for e in entries])
        self.assertEqual(plugin.translate_batch([], context), [])
"""
    elif template == 'text':
        behavior = """        context = self.context(metadata={'interactive': True, 'command_context': 'synthetic'})
        plugin = self.activate(context)
        for sources in (['Selected text'], []):
            context.mock_service('workbench', {
                'command.texts.open': lambda p: {'id': 'snapshot', 'count': len(sources)},
                'command.texts.read': lambda p: [{'id': str(i), 'source': text, 'translation': '', 'speaker': '', 'entry_type': 'dialogue', 'character_id': '', 'version': '', 'character': {}} for i, text in enumerate(sources)],
                'command.texts.close': lambda p: None})
            self.assertEqual(plugin.run('run', context), {'texts': sources})
"""
    (root/'test_plugin.py').write_text('import unittest\nfrom renpylens_sdk.testing import PluginTestCase\n\nclass TestPlugin(PluginTestCase):\n    def test_behavior(self):\n'+behavior, encoding='utf-8')
    check_plugin(root)


def package_plugin(root, output=None, *, dry_run=False, verify=False):
    from .packaging import package
    return package(root, output, dry_run=dry_run, verify=verify)


def _package_plugin(root, output, *, schema, services, events, verify=False):
    """Internal adapter: callers own additional native resource validation."""
    from .packaging import package
    return package(root, output, verify=verify,
                   checker=lambda path: _check_plugin(path, schema=schema, services=services, events=events))
