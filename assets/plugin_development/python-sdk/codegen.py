"""Generate Python service types directly from JSON service contracts."""
import json


def identifier(value):
    return 'T_' + ''.join(char if char.isascii() and char.isalnum() else '_'+format(ord(char),'x')+'_' for char in value)


def plugin_python(manifest):
    from .authoring_services import SERVICES, DEFINITIONS, EVENTS
    declared=manifest.get('services',{})
    services={name:SERVICES.get(name,spec) for name,spec in declared.get('provides',{}).items()}
    services.update({name:SERVICES[name] for group in ('requires', 'optional_requires') for name in declared.get(group,{}) if name in SERVICES})
    events={name:EVENTS.get(name,spec) for name,spec in manifest.get('events',{}).items()}
    events.update({name:EVENTS[name] for name in manifest.get('subscribes',[]) if name in EVENTS})
    from .authoring import referenced_definitions
    definitions = referenced_definitions({'services': {name: spec for name, spec in services.items() if name in SERVICES}, 'events': events}, DEFINITIONS)
    services = {name: {**spec, '$defs': referenced_definitions(spec, spec.get('$defs', DEFINITIONS))} for name, spec in services.items()}
    text=python_services(services,definitions,events,class_name='PluginServices')
    text=text.replace('from .client import','from renpylens_sdk.client import')
    return text+'\nclass Services(PluginServices):\n    def __init__(self, context): self.context = context\n    def _require(self, service): return self.context.require(service)\n    def _subscribe(self, event, callback): return self.context.subscribe(event, callback)\n'


def python_services(services, definitions=None, events=None, *, class_name='ServiceConsumer'):
    definitions = definitions or {}
    types, clients, requires = [], [], []
    local_refs = {}
    def annotation(schema, name):
        if '$ref' in schema:
            key=schema['$ref'].split('/')[-1]
            return local_refs.get(key,identifier(key))
        if 'enum' in schema: return 'Literal[' + ', '.join(repr(v) for v in schema['enum']) + ']'
        if 'oneOf' in schema or 'anyOf' in schema:
            return ' | '.join(annotation(s,name+'_'+str(i)) for i,s in enumerate(schema.get('oneOf',schema.get('anyOf'))))
        kind = schema.get('type')
        if kind == 'array': return 'list['+annotation(schema.get('items',{}),name+'_item')+']'
        if kind == 'object':
            properties = schema.get('properties',{})
            if not properties and schema.get('additionalProperties') is not False: return 'dict[str, '+annotation(schema.get('additionalProperties',{}) if isinstance(schema.get('additionalProperties'),dict) else {},name+'_value')+']'
            fields = []
            for key,value in properties.items():
                value_type = annotation(value,name+'_'+identifier(key))
                fields.append(repr(key)+': '+('Required' if key in schema.get('required',[]) else 'NotRequired')+'['+repr(value_type)+']')
            types.append(name+' = TypedDict('+repr(name)+', {'+', '.join(fields)+'})')
            return name
        return {'string':'str','integer':'int','number':'float','boolean':'bool','null':'None'}.get(kind,'Any')
    for name,schema in definitions.items():
        target = identifier(name)
        value = annotation(schema,target)
        if value != target: types.append(target+': TypeAlias = '+repr(value))
    for service,spec in services.items():
        prefix = identifier(service)
        local_refs = {key:prefix+'_'+identifier(key) for key,schema in spec.get('$defs',{}).items() if definitions.get(key)!=schema}
        for name,schema in spec.get('$defs',{}).items():
            if name in local_refs:
                value=annotation(schema,local_refs[name])
                if value!=local_refs[name]:types.append(local_refs[name]+': TypeAlias = '+repr(value))
        methods = []
        for method,contract in spec['methods'].items():
            name = prefix+'_'+identifier(method)
            params = annotation(contract['params'],name+'_params')
            result = annotation(contract['result'],name+'_result')
            progress = annotation(contract.get('progress',{}),name+'_progress')
            optional = ' = ...' if not contract['params'].get('required') else ''
            methods.append('    '+('@overload\n    ' if len(spec['methods'])>1 else '')+
                'def call(self, method: Literal['+repr(method)+'], params: '+params+optional+', *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[['+progress+'], object] | None = ...) -> '+result+': ...')
        clients.append('class '+prefix+'(Protocol):\n    service: str\n    def providers(self) -> list[str]: ...\n'+'\n'.join(methods))
        requires.append('    @overload\n    def require(self, service: Literal['+repr(service)+']) -> '+prefix+': ...')
    event_types=[]
    local_refs = {}
    for event,schema in (events or {}).items():
        event_types.append('    @overload\n    def subscribe(self, event: Literal['+repr(event)+'], callback: Callable[['+annotation(schema,identifier(event)+'_event')+'], object]) -> Callable[[], None]: ...')
    preamble = '''# Generated from service contracts. Do not edit.
from __future__ import annotations
from typing import Any, Callable, Literal, NotRequired, Protocol, Required, TypeAlias, TypedDict, overload
from .client import Cancellation, ServiceClient
'''
    require_methods = '\n'.join(requires)+'''\n    @overload
    def require(self, service: str) -> Any: ...
    def require(self, service): return self._require(service)
''' if requires else '''    def require(self, service: str) -> Any: return self._require(service)
'''
    subscribe_methods = '\n'.join(event_types)+'''
    def subscribe(self, event, callback): return self._subscribe(event, callback)
''' if event_types else '''    def subscribe(self, event: str, callback: Callable) -> Callable[[], None]: return self._subscribe(event, callback)
'''
    if len(event_types)==1:
        subscribe_methods=event_types[0].replace('    @overload\n','').replace(': ...',': return self._subscribe(event, callback)')+'\n'
    return (preamble+'\n'+'\n'.join(dict.fromkeys(types))+'\n\n'+'\n\n'.join(clients)+
            '\n\nclass '+class_name+':\n'+require_methods+
            '    def _require(self, service) -> Any: raise NotImplementedError\n'+subscribe_methods+
            '    def _subscribe(self, event, callback) -> Any: raise NotImplementedError\n')


def ts_type(field):
    if 'anyOf' in field or 'oneOf' in field:
        return ' | '.join(ts_type(option) for option in field.get('anyOf',field.get('oneOf')))
    if '$ref' in field:
        return field['$ref'].split('/')[-1]
    if 'enum' in field:
        return ' | '.join(json.dumps(v) for v in field['enum'])
    kind = field.get('type')
    if kind == 'array':
        return f"Array<{ts_type(field['items'])}>"
    if kind == 'object' and 'properties' in field:
        required = field.get('required', [])
        value = '{ ' + '; '.join(f'{json.dumps(key)}{"" if key in required else "?"}: {ts_type(value)}'
                                for key,value in field['properties'].items()) + ' }'
        return value + (' & Record<string, unknown>' if field.get('additionalProperties') is True else '')
    if kind == 'object' and isinstance(field.get('additionalProperties'), dict):
        return 'Record<string, ' + ts_type(field['additionalProperties']) + '>'
    return {'string':'string','integer':'number','number':'number','boolean':'boolean',
            'object':'Record<string, unknown>','null':'null'}.get(kind, 'unknown')


def plugin_typescript(manifest):
    contracts = manifest.get('services',{}).get('provides',{})
    from .authoring_services import SERVICES as canonical
    from .contracts import check_service, check_schema
    custom = {name:spec for name,spec in contracts.items() if name not in canonical}
    text = '// Generated from plugin.json. Do not edit.\nimport "@renpylens/web-sdk/services";\n'
    text += 'declare module "@renpylens/web-sdk/services" {\n'
    def resolve(node, names):
        if isinstance(node,dict):
            if '$ref' in node:return {'$ref':'#/$defs/'+names[node['$ref'].split('/')[-1]]}
            return {key:resolve(value,names) for key,value in node.items()}
        if isinstance(node,list):return [resolve(value,names) for value in node]
        return node
    definitions = {}
    from .authoring import referenced_definitions
    for name,spec in custom.items():
        check_service(spec)
        spec = {**spec, '$defs': referenced_definitions(spec, spec.get('$defs', {}))}
        custom[name] = spec
        names = {key:'Plugin_'+name.encode().hex()+'_'+key.encode().hex() for key in spec.get('$defs',{})}
        definitions[name] = names
        for key,definition in spec.get('$defs',{}).items():
            text += '  type '+names[key]+' = '+ts_type(resolve(definition,names))+';\n'
    for interface,field in (('ServiceParams','params'),('ServiceResults','result'),('ServiceProgress','progress')):
        text += '  interface '+interface+' {\n'
        for name,spec in custom.items():
            fields = {method:resolve(contract.get(field,{}),definitions[name]) for method,contract in spec['methods'].items()}
            text += '    '+json.dumps(name)+': '+ts_type({'type':'object','properties':fields,'required':list(fields)})+';\n'
        text += '  }\n'
    text += '  interface ServiceEvents {\n'
    for name,schema in manifest.get('events',{}).items():
        if not schema:continue
        check_schema(schema)
        text += '    '+json.dumps(name)+': '+ts_type(schema)+';\n'
    return text+'  }\n}\n'

