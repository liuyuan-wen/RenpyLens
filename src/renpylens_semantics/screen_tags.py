"""Possible native screen names behind hide targets; no screen code is run."""
import ast
import io
import re
import tokenize

from .expressions import source
from .runtime_compat import parse_python, string_types, text as text_value
from .static_values import constant_value


def _tag_pattern(node):
    value, known = constant_value(source(node))
    if known and isinstance(value, string_types):
        return '^' + re.escape(value) + '$'
    # Native string formatting preserves its literal prefix. The substituted
    # part remains open; the export process's current loop value is not fixed.
    template, separator = None, ''
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        template, separator = node.left, '%'
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
          and node.func.attr == 'format'):
        template, separator = node.func.value, '{'
    if template is not None:
        value, known = constant_value(source(template))
        if known and isinstance(value, string_types):
            return '^' + re.escape(value.split(separator, 1)[0]) + '.*$'
    return '^.*$'


def collect_screen_tags(registry, nodes=()):
    """Inventory explicit aliases in screen actions and script Python/statements."""
    aliases = set()

    def calls(tree):
        from .engine_contracts import native_function
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            action = (isinstance(call.func, ast.Name) and call.func.id in ('Show', 'ShowTransient', 'ToggleScreen')
                      and registry.native_action(call.func.id))
            candidate = registry.value(call.func)
            native = (native_function(candidate, 'show_screen', ('renpy.display.screen',)) or
                      native_function(candidate, 'call_screen', ('renpy.exports', 'renpy.exports.statementexports')))
            if not action and not native:
                continue
            keywords, open_keywords = {}, False
            for keyword in call.keywords:
                if keyword.arg is not None:
                    keywords[keyword.arg] = keyword.value
            unpacked = [item.value for item in call.keywords if item.arg is None]
            if getattr(call, 'kwargs', None) is not None:
                unpacked.append(call.kwargs)
            for mapping in unpacked:
                value, closed = constant_value(source(mapping))
                if closed and isinstance(value, dict):
                    keywords.update((key, ast.parse(repr(item), mode='eval').body) for key, item in value.items())
                else:
                    open_keywords = True
            target_node = call.args[0] if call.args else keywords.get('screen' if action else '_screen_name')
            name, known = constant_value(source(target_node)) if target_node is not None else (None, False)
            name = name if known and isinstance(name, string_types) else None
            tags = [keywords['_tag']] if '_tag' in keywords else []
            if open_keywords:
                tags.append(None)
            for tag in tags:
                if tag is not None and constant_value(source(tag)) == (None, True):
                    continue  # _tag=None uses the screen declaration's tag.
                aliases.add((_tag_pattern(tag) if tag is not None else '^.*$', name))

    for record in registry.screens.values():
        for field in ('actions', 'python', 'expressions'):
            for item in record.get(field, ()):
                text = item if isinstance(item, string_types) else item.get('source', '')
                if '_tag' not in text and '**' not in text:
                    continue
                try:
                    calls(parse_python(text))
                except SyntaxError:
                    continue  # The ordinary screen analysis retains the error.
    for node in nodes:
        kind = type(node).__name__
        if kind in ('Python', 'EarlyPython'):
            path = getattr(node, 'filename', '').replace('\\', '/').lower()
            if '/renpy/common/' in '/' + path:
                continue  # Native deferred actions are inspected at their game call sites.
            text = getattr(getattr(node, 'code', None), 'source', '') or ''
            if '_tag' not in text and '**' not in text:
                continue
            try:
                calls(parse_python(text))
            except SyntaxError:
                continue
        elif kind == 'UserStatement':
            line = getattr(node, 'line', '') or ''
            if not re.match(r'\s*(?:show|call)\s+screen\b', line):
                continue
            parsed = getattr(node, 'parsed', None)
            data = parsed[1] if isinstance(parsed, (tuple, list)) and len(parsed) > 1 else {}
            if isinstance(data, dict) and data.get('tag'):
                name = data.get('name')
                if data.get('expression'):
                    name, known = constant_value(name or '')
                    name = name if known and isinstance(name, string_types) else None
                aliases.add(('^' + re.escape(data['tag']) + '$', name))
            else:
                # Older ASTs can defer statement parsing. Tokens distinguish
                # an `as` clause from the same words inside a quoted argument.
                try:
                    tokens = [(item[0], item[1]) for item in tokenize.generate_tokens(io.StringIO(text_value(line)).readline)]
                except (tokenize.TokenError, IndentationError):
                    continue
                for index, token in enumerate(tokens[:-1]):
                    if token == (tokenize.NAME, 'as') and tokens[index + 1][0] == tokenize.NAME:
                        match = re.match(r'\s*(?:show|call)\s+screen\s+(\w+)', line)
                        name = match.group(1) if match and match.group(1) != 'expression' else None
                        aliases.add(('^' + re.escape(tokens[index + 1][1]) + '$', name))
    registry.screen_tag_nodes = tuple(nodes)
    registry.screen_tag_inventory = (registry.screens, [(re.compile(pattern), name) for pattern, name in
        sorted(aliases, key=lambda item: (item[0], item[1] or ''))])


def hidden_screen_targets(registry, target):
    inventory = registry.screen_tag_inventory
    if inventory is None or inventory[0] is not registry.screens:
        collect_screen_tags(registry, registry.screen_tag_nodes)
        inventory = registry.screen_tag_inventory
    targets = {name for name, record in registry.screens.items() if name == target or record.get('tag') == target}
    unknown = False
    for pattern, name in inventory[1]:
        if pattern.match(target):
            if name is None:
                unknown = True
            elif name in registry.screens:
                targets.add(name)
    return sorted(targets), ('dynamic-screen-hide-target',) if unknown else ()
