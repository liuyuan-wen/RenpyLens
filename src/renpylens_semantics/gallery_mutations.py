"""Evidence from catalog methods and property setters, without executing them."""
import ast
import types

from .expressions import source
from .function_source import function_syntax
from .gallery_static import Unresolved
from .runtime_compat import static_attribute
from .static_values import constant_value


def method_events(reader, objects, text):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    events = []

    def bound(function, receiver, args, keywords):
        syntax = function_syntax(function, reader.registry.renpy)
        if syntax is None or syntax.args.vararg or syntax.args.kwarg:
            return None, {}
        names = [getattr(p, 'arg', getattr(p, 'id', '')) for p in syntax.args.args]
        scope = dict(zip(names, [receiver] + args))
        scope.update(keywords)
        for name, default in zip(names[len(names)-len(syntax.args.defaults):], syntax.args.defaults):
            if name not in scope:
                scope[name] = reader.expand(default, scope)
        return (syntax, scope) if all(name in scope for name in names) else (None, {})

    def walk(statements, scope, when='True'):
        states = [(scope, when)]
        for statement in statements:
            next_states = []
            for local, guard in states:
                if isinstance(statement, ast.Return):
                    continue
                if isinstance(statement, ast.If):
                    test = source(reader.expand(statement.test, local))
                    truth, known = constant_value(test)
                    for branch, polarity in ((statement.body, test), (statement.orelse, 'not (%s)' % test)):
                        if known and bool(truth) != (branch is statement.body):
                            continue
                        for result in walk(branch, dict(local), guard if known else '(%s) and (%s)' % (guard, polarity)):
                            if result[0] == 'state':
                                next_states.append(result[1:])
                            else:
                                yield result
                    continue
                yield 'statement', statement, local, guard
                if isinstance(statement, ast.Assign):
                    for target in statement.targets:
                        if isinstance(target, ast.Name):
                            local[target.id] = reader.expand(statement.value, local)
                next_states.append((local, guard))
            states = next_states
        for local, guard in states:
            yield 'state', local, guard

    calls = []
    for result in walk(tree.body, {}):
        if result[0] == 'statement':
            _, statement, local, guard = result
            if isinstance(statement, (ast.Expr, ast.Assign)):
                calls.extend((call, local, guard) for call in ast.walk(statement.value)
                             if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute))
    for call, outer_scope, outer_guard in calls:
        try:
            receiver = reader.read(call.func.value, outer_scope)
        except Unresolved:
            continue
        if id(receiver) not in objects:
            continue
        method = static_attribute(type(receiver), call.func.attr, None)
        if type(method) is not types.FunctionType:
            continue
        args = [reader.expand(arg, outer_scope) for arg in call.args]
        syntax, scope = bound(method, receiver, args, {kw.arg: reader.expand(kw.value, outer_scope) for kw in call.keywords})
        if syntax is None:
            continue
        self_name = getattr(syntax.args.args[0], 'arg', getattr(syntax.args.args[0], 'id', ''))
        for result in walk(syntax.body, scope, outer_guard):
            if result[0] != 'statement':
                continue
            _, statement, local, guard = result
            if not isinstance(statement, ast.Assign):
                continue
            for target in statement.targets:
                if not isinstance(target, ast.Attribute) or source(target.value) != self_name:
                    continue
                prop = static_attribute(type(receiver), target.attr, None)
                if not isinstance(prop, property) or prop.fset is None:
                    continue
                value = reader.expand(statement.value, local)
                setter, setter_scope = bound(prop.fset, receiver, [value], {})
                if setter is None:
                    continue
                for write in walk(setter.body, setter_scope, guard):
                    if write[0] != 'statement':
                        continue
                    _, operation, actuals, when = write
                    if not isinstance(operation, ast.Expr) or not isinstance(operation.value, ast.Call):
                        continue
                    mutation = operation.value
                    if not isinstance(mutation.func, ast.Attribute) or mutation.func.attr not in ('append', 'add') or len(mutation.args) != 1:
                        continue
                    container = source(reader.expand(mutation.func.value, actuals))
                    item = source(reader.expand(mutation.args[0], actuals))
                    fact = '%s in %s' % (item, container)
                    if 'persistent.' in container:
                        events.append(dict(source=fact, guard=when))
    return events
