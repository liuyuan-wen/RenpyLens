"""GUI-independent plugin validation, shared by discovery and execution."""
import math
import json
from pathlib import Path
SCHEMA = json.loads(Path(__file__).with_name('manifest_schema.json').read_text(encoding='utf-8'))

def validate_schema(value, name):
    from renpylens_sdk.contracts import validate, ServiceError
    try: validate(value,SCHEMA['$defs'][name],SCHEMA['$defs'],name)
    except ServiceError as error: raise ValueError(str(error)) from error

def default_value(field):
    return field.get('default', False if field['type'] == 'boolean' else [] if field['type'] == 'multiselect' else 0 if field['type'] in ('integer', 'number', 'slider') else '')

def validate_value(field, value, custom=()):
    kind, key = field.get('type', 'text'), field['id']
    choices = [item['value'] if isinstance(item, dict) else item for item in field.get('options', [])]
    if kind in ('text', 'password', 'textarea', 'managed_choice') and not isinstance(value, str):
        raise ValueError('Expected text: ' + key)
    if kind == 'boolean' and type(value) is not bool:
        raise ValueError('Expected a switch value: ' + key)
    if kind in ('integer', 'number', 'slider'):
        if type(value) not in (int, float) or not math.isfinite(value) or (kind == 'integer' and type(value) is not int):
            raise ValueError('Expected a number: ' + key)
        if not field.get('min', -1e9) <= value <= field.get('max', 1e9):
            raise ValueError('Value outside its range: ' + key)
    if kind == 'choice' and value not in choices:
        raise ValueError('Unknown option: ' + key)
    if kind == 'multiselect' and (not isinstance(value, list) or any(v not in choices for v in value) or len(set(value)) != len(value)):
        raise ValueError('Invalid selections: ' + key)
    if kind == 'managed_choice' and value and value not in [*choices, *custom]:
        raise ValueError('Unknown option: ' + key)
    if field.get('required') and (value is None or value == '' or value == []):
        raise ValueError('Required field: ' + key)

def validate_inputs(command, inputs, options=None):
    fields = {field['id']: field for field in command.get('inputs', [])}
    if not isinstance(inputs, dict) or inputs.keys() - fields.keys():
        raise ValueError('Unknown command input')
    result = {key: inputs.get(key, default_value(field)) for key, field in fields.items()}
    for key, field in fields.items():
        validate_value(field, result[key], (options or {}).get(command["id"] + ":" + key, []))
    return result

def validate_page(page, settings, commands):
    validate_schema(page, 'PluginPage')
    commands = {row['id']: row for row in commands}
    settings = {row['id']: row for row in settings}
    caps = set(page['capabilities'])
    if 'settings.write' in caps and 'settings.read' not in caps:
        raise ValueError('Settings write requires settings read')
    def visit(nodes):
        for node in nodes:
            kind = node['type']
            command = node.get('command', page.get('command'))
            if command and command not in commands:
                raise ValueError('Unknown UI command: ' + command)
            for name in ('visibleWhen', 'disabledWhen'):
                condition = node.get(name)
                if condition:
                    condition_command = condition.get('command', page.get('command'))
                    fields = settings if condition.get('source', 'settings') == 'settings' else {f['id']: f for f in commands.get(condition_command, {}).get('inputs', [])}
                    if condition['field'] not in fields:
                        raise ValueError('Unknown condition field')
                    if condition.get('source', 'settings') == 'settings' and 'settings.read' not in caps:
                        raise ValueError('Missing settings.read capability')
            if kind == 'field':
                fields = settings if node.get('source', 'settings') == 'settings' else {f['id']: f for f in commands.get(command, {}).get('inputs', [])}
                if node.get('field') not in fields:
                    raise ValueError('Unknown UI field')
                if node.get('source', 'settings') == 'settings' and 'settings.read' not in caps:
                    raise ValueError('Missing settings.read capability')
            required = {'command': 'commands.run', 'cancel': 'commands.run', 'progress': 'commands.run', 'results': 'commands.run', 'texts': 'texts.read', 'preview': 'changes.preview'}.get(kind)
            if required and required not in caps:
                raise ValueError('Missing capability: ' + required)
            if kind == 'command' and not command:
                raise ValueError('Missing UI command')
            visit(node.get('children', []))
    if 'entry' in page and 'content' in page:
        raise ValueError('A page declares either entry or content')
    if 'entry' not in page and 'content' not in page:
        raise ValueError('A page must declare entry or content')
    visit(page.get('content', []))
