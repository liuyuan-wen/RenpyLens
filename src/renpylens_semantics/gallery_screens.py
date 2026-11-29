"""Bind gallery screen parameters and transient catalog lists statically."""
import ast
import re
import types

from .expressions import source
from .function_effects import plain_scalar
from .gallery_static import Unresolved
from .runtime_compat import string_types


def screen_actions(reader, screens):
    by_name = dict((screen.get('name', str(index)), screen) for index, screen in enumerate(screens))
    functions = {}
    def replays(function, active=()):
        if type(function) is not types.FunctionType or function in active:
            return False
        if function not in functions:
            code = getattr(function, '__code__', getattr(function, 'func_code', None))
            names = code.co_names
            namespace = getattr(function, '__globals__', getattr(function, 'func_globals', {}))
            functions[function] = ('Replay' in names or 'call_replay' in names or any(
                replays(namespace.get(name), active + (function,)) for name in names))
        return functions[function]
    selected = set()
    for name, screen in by_name.items():
        if re.search(r'galler|replay|album|(?:^|_)cg(?:_|$)', name, re.I):
            selected.add(name)
        for item in list(screen.get('actions', ())) + list(screen.get('python', ())):
            try:
                tree = ast.parse(item.get('source', ''))
            except SyntaxError:
                continue
            if any(isinstance(node, ast.Name) and (node.id == 'Replay' or replays(vars(reader.registry.renpy.store).get(node.id)))
                   or isinstance(node, ast.Attribute) and node.attr == 'call_replay' for node in ast.walk(tree)):
                selected.add(name)
    # Include callers that supply a gallery screen's data parameters.
    changed = True
    while changed:
        changed = False
        for name, screen in by_name.items():
            if name in selected:
                continue
            if any(any(re.search(r'[\"\']' + re.escape(target) + r'[\"\']', item.get('source', '')) for target in selected)
                   for item in screen.get('actions', ())):
                selected.add(name)
                changed = True
    pending = [(screen, {}) for name, screen in by_name.items() if name in selected]
    visited = set()
    while pending:
        screen, initial = pending.pop()
        signature = (screen.get('name', str(id(screen))), tuple(sorted((name, repr(value) if plain_scalar(value) else id(value))
                                                 for name, value in initial.items())))
        if signature in visited:
            continue
        visited.add(signature)
        base = dict(initial)
        for name, text, kind in screen.get('parameter_declarations', ()):
            if name not in base and text is not None:
                try:
                    base[name] = reader.read(ast.parse(text, mode='eval').body, base)
                except (SyntaxError, Unresolved):
                    pass
        for item in screen.get('defaults', ()):
            try:
                base[item['name']] = reader.read(ast.parse(item['source'], mode='eval').body, base)
            except (SyntaxError, Unresolved):
                pass
        if any(text is None and kind == 1 and name not in base for name, text, kind in screen.get('parameter_declarations', ())):
            continue
        # Some screens build a filtered list with append statements before
        # drawing buttons. Enumerate its source loops to keep every category.
        generated = {}
        for item in screen.get('python', ()):
            try:
                statements = ast.parse(item['source']).body
            except SyntaxError:
                continue
            for scope in reader.scopes(item, base):
                for statement in statements:
                    if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
                        continue
                    call = statement.value
                    if not isinstance(call.func, ast.Attribute) or call.func.attr != 'append' or not isinstance(call.func.value, ast.Name) or len(call.args) != 1:
                        continue
                    try:
                        value = reader.read(call.args[0], scope)
                    except Unresolved:
                        continue
                    target = call.func.value.id
                    generated.setdefault(target, []).append(value)
                    base[target] = generated[target]
        ui_names = set(screen.get('parameters', ())) | {'main_menu', '_in_replay'}
        ui_names.update(item['name'] for item in screen.get('defaults', ()))
        for item in screen.get('actions', ()):
            try:
                tree = ast.parse(item['source'], mode='eval')
            except SyntaxError:
                continue
            for call in ast.walk(tree):
                if isinstance(call, ast.Call) and source(call.func) in ('SetVariable', 'SetScreenVariable', 'ToggleVariable', 'ToggleScreenVariable') and call.args:
                    try:
                        name = ast.literal_eval(call.args[0])
                        if isinstance(name, string_types) and '.' not in name:
                            ui_names.add(name)
                    except (ValueError, TypeError):
                        pass
        for item in screen.get('actions', ()):
            try:
                tree = ast.parse(item['source'], mode='eval')
            except SyntaxError:
                continue
            for scope in reader.scopes(item, base):
                yield item, tree, scope, ui_names, screen
                for call in ast.walk(tree):
                    if not isinstance(call, ast.Call) or source(call.func) not in ('Show', 'ShowMenu') or not call.args:
                        continue
                    try:
                        name = reader.read(call.args[0], scope)
                        if name not in by_name:
                            continue
                        offset = 1 if source(call.func) == 'ShowMenu' else 2
                        names = [row[0] for row in by_name[name].get('parameter_declarations', ()) if row[2] == 1]
                        arguments = dict((parameter, reader.read(value, scope)) for parameter, value in zip(names, call.args[offset:]))
                        arguments.update((kw.arg, reader.read(kw.value, scope)) for kw in call.keywords if kw.arg)
                    except (Unresolved, TypeError):
                        continue
                    pending.append((by_name[name], arguments))


def without_ui(node, names):
    """Remove proven page/tab controls from an entry's unlock prerequisites."""
    if isinstance(node, ast.BoolOp):
        return ast.BoolOp(op=node.op, values=[without_ui(value, names) for value in node.values])
    references = {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}
    if references & names:
        return ast.parse('True', mode='eval').body
    return node
