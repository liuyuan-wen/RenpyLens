"""Public authoring contract projection. Never imports host contracts."""
from copy import deepcopy
import json
from pathlib import Path
from .authoring_services import CATALOG, DEFINITIONS, EVENTS, SERVICES


def manifest_schema():
    return json.loads(Path(__file__).with_name('authoring_manifest.json').read_text(encoding='utf-8'))


def referenced_definitions(schema, definitions):
    found = {}
    def visit(node):
        if isinstance(node, list):
            for value in node: visit(value)
        elif isinstance(node, dict):
            reference = node.get('$ref', '')
            if reference.startswith('#/$defs/'):
                name = reference[8:]
                if name not in definitions: raise ValueError('Missing schema definition: '+name)
                if name not in found:
                    found[name] = deepcopy(definitions[name])
                    visit(definitions[name])
            for key, value in node.items():
                if key != '$defs': visit(value)
    visit(schema)
    return found


def inspect_catalog(*, service=None, event=None, summary=False, all_audiences=False, online=None):
    online = online or {}
    catalog = deepcopy(CATALOG)
    contracts = deepcopy(SERVICES)
    for name, info in online.get('catalog', {}).get('services', {}).items():
        if name not in contracts and info.get('custom') is True and info.get('audience') in ('business', 'advanced', 'infrastructure'):
            contract = online.get('contracts', {}).get(name)
            if contract:
                catalog['services'][name] = deepcopy(info)
                contracts[name] = deepcopy(contract)
    if service and service not in catalog['services']: raise LookupError('UNKNOWN_SERVICE')
    if event and event not in EVENTS: raise LookupError('UNKNOWN_EVENT')
    selected = {name: info for name, info in catalog['services'].items()
                if (service == name or not service and (all_audiences or info.get('audience') == 'business')) and not event}
    def related_events(name, info):
        declared = info.get('events', [])
        description = ' '.join(str(info.get(key, '')) for key in ('description', 'description_zh'))
        return {key for key in EVENTS if key in declared or key.startswith(name+'.') or key in description}
    event_names = {event} if event else set(catalog.get('events', {})) if not service else related_events(service, selected[service])
    result = {'catalog': {'services': {}, 'events': {name: catalog.get('events', {}).get(name, {}) for name in event_names}},
              'contracts': {}, 'services': {}, 'provider_versions': {}}
    if not service and not event and not summary:
        result['catalog'].update({key: value for key, value in catalog.items() if key not in ('services','events')})
    if summary:
        result['catalog']['events'] = {name: {'name': name, **{key: info[key] for key in ('title','description','context','example') if key in info}} for name, info in result['catalog']['events'].items()}
    for name, info in selected.items():
        contract = contracts[name]
        definitions = referenced_definitions(contract, contract.get('$defs', DEFINITIONS))
        contract['$defs'] = definitions
        if summary:
            row = {key: deepcopy(info[key]) for key in ('title','description','audience','context','version','example') if key in info}
            row.update(name=name, method_names=list(contract['methods']), event_names=sorted(related_events(name, info)), version=contract.get('version'), availability=bool(online.get('services', {}).get(name)))
        else:
            row = {**info, 'contract': contract}
            result['contracts'][name] = contract
            for key in ('services','provider_versions'):
                if name in online.get(key, {}): result[key][name] = deepcopy(online[key][name])
        result['catalog']['services'][name] = row
    if service and not summary:
        result['events'] = {name: deepcopy(EVENTS[name]) for name in sorted(event_names)}
        result['$defs'] = referenced_definitions(result['events'], DEFINITIONS)
    if event and not summary:
        schema = deepcopy(EVENTS[event])
        result['event'] = {'name': event, 'payload': schema, '$defs': referenced_definitions(schema, DEFINITIONS),
                           'example': 'TestContext.event'}
    if summary:
        for key in ('contracts', 'services', 'provider_versions'): result.pop(key, None)
    return result


def inspect_service(name, **kwargs):
    return inspect_catalog(service=name, **kwargs)


def inspect_event(name, **kwargs):
    return inspect_catalog(event=name, **kwargs)
