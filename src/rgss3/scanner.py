"""Scan event dialogue without loading Ruby or evaluating game scripts."""
import re
from .marshal import loads, RubyObject, text
from .resources import Resources
from .text import normalize, speaker


def field(obj, name, default=None):
    return obj.fields.get('@' + name, default) if isinstance(obj, RubyObject) else default


def _actors(resources, check):
    resource = 'data/actors.rvdata2'
    if resource not in resources.entries:
        return {}
    result = {}
    for actor in loads(resources.read(resource), check):
        check()
        identity = field(actor, 'id')
        name = text(field(actor, 'name', '')).strip()
        if type(identity) is int and identity > 0:
            result[f'⟦RL_N_{identity}⟧'] = name
    return result


def actor_profiles(executable, check):
    return [dict(character_id='rpgmaker_vx_ace:' + token, who=name)
            for token, name in _actors(Resources(executable, check), check).items() if name]


def event_lists(name, data):
    if re.search(r'/map\d+\.rvdata2$', name):
        for event in field(data, 'events', {}).values():
            for page in field(event, 'pages', []): yield field(page, 'list', [])
    elif name.endswith('/commonevents.rvdata2'):
        for event in data:
            if event: yield field(event, 'list', [])
    elif name.endswith('/troops.rvdata2'):
        for troop in data:
            if troop:
                for page in field(troop, 'pages', []): yield field(page, 'list', [])


def command_texts(commands):
    index = 0
    while index < len(commands):
        command = commands[index]
        code, params = field(command, 'code', 0), field(command, 'parameters', [])
        if code in (101, 105):
            lines = []
            index += 1
            while index < len(commands) and field(commands[index], 'code') == (401 if code == 101 else 405):
                lines.append(text(field(commands[index], 'parameters')[0]))
                index += 1
            raw = '\n'.join(lines)
            yield raw, 'dialogue', speaker(raw)
            continue
        if code == 102 and params:
            for choice in params[0]: yield text(choice), 'choice', ''
        index += 1


def scan(executable, on_chunk=None, cancel_requested=None, collect=True, progress=None):
    class Cancelled(Exception): pass
    def check():
        if cancel_requested and cancel_requested(): raise Cancelled()
    from core.dialogue_identity import script_entry
    rows, chunk = [], []
    try:
        resources = Resources(executable, check)
        actors = _actors(resources, check)
        names = sorted(n for n in resources.entries if re.fullmatch(r'data/(?:map\d+|commonevents|troops)\.rvdata2', n))
        for number, name in enumerate(names):
            check()
            data = loads(resources.read(name), check)
            for event_index, commands in enumerate(event_lists('/' + name, data)):
                for ordinal, (raw, kind, who) in enumerate(command_texts(commands)):
                    check()
                    source = normalize(raw)
                    if not source: continue
                    identity = 'rpgmaker_vx_ace:' + who if who else ''
                    for token, actor_name in actors.items(): who = who.replace(token, actor_name)
                    row = dict(source=source, entry_type=kind, speaker=who)
                    if identity: row['character_id'] = identity
                    row = script_entry(row, 'rpgmaker_vx_ace', {'resource':name, 'event_list':event_index, 'ordinal':ordinal})
                    if collect: rows.append(row)
                    chunk.append(row)
                    if len(chunk) >= 200:
                        if on_chunk: on_chunk(chunk)
                        chunk = []
            if progress: progress(number + 1, len(names), name)
        check()
        if chunk and on_chunk: on_chunk(chunk)
    except Cancelled:
        pass
    return rows
