"""Prove finite string returns through bounded native numeric control flow."""
import ast
from collections import namedtuple
import math

from .engine_contracts import native_float_random, native_function
from .expressions import source
from .runtime_compat import string_types
from .static_values import constant_value


Number = namedtuple('Number', 'low high')
Strings = namedtuple('Strings', 'values')
Sequence = namedtuple('Sequence', 'values')


class Incomplete(Exception):
    pass


def _number(low, high):
    try:
        if math.isinf(low) or math.isinf(high) or math.isnan(low) or math.isnan(high):
            raise Incomplete()
    except (OverflowError, TypeError):
        raise Incomplete()
    return Number(low, high)


def _shape(shape):
    if not shape:
        return None
    if not isinstance(shape, dict):
        shape = {'type': shape}
    if shape['type'] == 'string' and shape.get('values'):
        return Strings(tuple(shape['values']))
    if shape['type'] == 'number' and shape.get('values'):
        return _number(min(shape['values']), max(shape['values']))
    if shape['type'] == 'number' and 'truth' in shape:
        return _number(int(shape['truth']), int(shape['truth']))
    if shape['type'] == 'container' and shape.get('container_kind') == 'sequence':
        length = shape.get('length')
        if length is None or not 0 <= length <= 64:
            return None
        items = shape.get('items', {})
        if items and not shape.get('closed_items'):
            return None
        return Sequence(tuple(_shape(items.get(repr(index), shape.get('element'))) for index in range(length)))
    return None


def exhaustive_string_returns(registry, syntax, parameter_types, constants, namespace):
    """Return a proven set only if every analyzed path returns a string.

    Loops traverse finite plain sequences. Arithmetic uses closed numeric
    intervals, including the upper endpoint of native random values, so a
    remaining path to the end keeps the function's implicit None return.
    No game callable, constructor, property or conversion is executed.
    """
    if not isinstance(syntax, ast.Module):
        return None
    try:
        environment = {name: _shape(shape) for name, shape in parameter_types.items()}
        for name, value in constants.items():
            if isinstance(value, string_types):
                environment[name] = Strings((value,))
            elif type(value) in (int, float, bool):
                environment[name] = _number(value, value)
    except Incomplete:
        return None
    returned, budget = [], [4096]

    def arithmetic(left, operator, right):
        if not isinstance(left, Number) or not isinstance(right, Number):
            raise Incomplete()
        if isinstance(operator, ast.Add):
            return _number(left.low + right.low, left.high + right.high)
        if isinstance(operator, ast.Sub):
            return _number(left.low - right.high, left.high - right.low)
        if isinstance(operator, ast.Mult):
            endpoints = [a * b for a in left for b in right]
            return _number(min(endpoints), max(endpoints))
        raise Incomplete()

    def value(node, env):
        literal, known = constant_value(source(node))
        if known and isinstance(literal, string_types):
            return Strings((literal,))
        if known and type(literal) in (int, float, bool):
            return _number(literal, literal)
        if isinstance(node, ast.Name):
            return env.get(node.id)
        if isinstance(node, (ast.Tuple, ast.List)):
            return Sequence(tuple(value(item, env) for item in node.elts))
        if isinstance(node, ast.IfExp):
            positive, negative = branch(node.test, env)
            alternatives = [value(expression, state)
                            for expression, state in ((node.body, positive), (node.orelse, negative))
                            if state is not None]
            if all(isinstance(item, Strings) for item in alternatives):
                return Strings(tuple(label for item in alternatives for label in item.values))
            if all(isinstance(item, Number) for item in alternatives):
                return _number(min(item.low for item in alternatives), max(item.high for item in alternatives))
            raise Incomplete()
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Dict):
            index = node.slice.value if type(node.slice).__name__ == 'Index' else node.slice
            keys = value(index, env)
            if not isinstance(keys, Strings) or len(node.value.keys) > 64:
                raise Incomplete()
            items = {}
            for key, item in zip(node.value.keys, node.value.values):
                if key is None:
                    raise Incomplete()
                literal, known = constant_value(source(key))
                result = value(item, env)
                if not known or not isinstance(literal, string_types) or not isinstance(result, Strings):
                    raise Incomplete()
                items[literal] = result
            if not all(key in items for key in keys.values):
                raise Incomplete()
            return Strings(tuple(label for key in keys.values for label in items[key].values))
        if isinstance(node, ast.BinOp):
            return arithmetic(value(node.left, env), node.op, value(node.right, env))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            operand = value(node.operand, env)
            if isinstance(operand, Number):
                return _number(-operand.high, -operand.low) if isinstance(node.op, ast.USub) else operand
        if isinstance(node, ast.Call) and not node.args and not node.keywords:
            if any(isinstance(part, ast.Name) and part.id in env for part in ast.walk(node.func)):
                raise Incomplete()
            candidate = registry.value(node.func, namespace)
            if native_float_random(registry, candidate, node, namespace=namespace) or native_function(
                    candidate, 'random', ('renpy.revertable', 'renpy.python')):
                return Number(0.0, 1.0)
        raise Incomplete()

    def bind(target, item, env):
        if isinstance(target, ast.Name):
            env[target.id] = item
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(item, Sequence) and len(target.elts) == len(item.values):
            for part, component in zip(target.elts, item.values):
                bind(part, component, env)
        else:
            raise Incomplete()

    def branch(test, env):
        if isinstance(test, (ast.Name, ast.UnaryOp)) and not isinstance(test, ast.Compare):
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
                opposite, same = branch(test.operand, env)
                return same, opposite
            numeric = value(test, env)
            if isinstance(numeric, Number):
                return (dict(env) if numeric.low != 0 or numeric.high != 0 else None,
                        dict(env) if numeric.low <= 0 <= numeric.high else None)
        if not isinstance(test, ast.Compare) or len(test.ops) != 1:
            raise Incomplete()
        left, right = value(test.left, env), value(test.comparators[0], env)
        if not isinstance(left, Number) or not isinstance(right, Number):
            raise Incomplete()
        operator = test.ops[0]
        if isinstance(operator, (ast.LtE, ast.Lt)):
            yes = left.low <= right.high if isinstance(operator, ast.LtE) else left.low < right.high
            no = left.high > right.low if isinstance(operator, ast.LtE) else left.high >= right.low
        elif isinstance(operator, (ast.GtE, ast.Gt)):
            yes = left.high >= right.low if isinstance(operator, ast.GtE) else left.high > right.low
            no = left.low < right.high if isinstance(operator, ast.GtE) else left.low <= right.high
        elif isinstance(operator, (ast.Eq, ast.NotEq)):
            equal = left.low <= right.high and right.low <= left.high
            different = not (left.low == left.high == right.low == right.high)
            yes, no = (equal, different) if isinstance(operator, ast.Eq) else (different, equal)
        else:
            raise Incomplete()
        positive, negative = dict(env) if yes else None, dict(env) if no else None
        # Narrow a plain variable against an exact numeric threshold. A
        # strict bound stays closed here; that overapproximation cannot
        # remove a genuine continuation through the end of the function.
        if (isinstance(test.left, ast.Name) and right.low == right.high
                and isinstance(operator, (ast.Lt, ast.LtE, ast.Gt, ast.GtE))):
            name, threshold = test.left.id, right.low
            lower_on_yes = isinstance(operator, (ast.GtE, ast.Gt))
            for state, lower in ((positive, lower_on_yes), (negative, not lower_on_yes)):
                if state is not None:
                    state[name] = _number(max(left.low, threshold), left.high) if lower else _number(left.low, min(left.high, threshold))
        return positive, negative

    def block(statements, states):
        for statement in statements:
            pending = []
            for env in states:
                budget[0] -= 1
                if budget[0] < 0:
                    raise Incomplete()
                if isinstance(statement, ast.Assign):
                    assigned = value(statement.value, env)
                    for target in statement.targets:
                        bind(target, assigned, env)
                    pending.append(env)
                elif isinstance(statement, ast.AugAssign) and isinstance(statement.target, ast.Name):
                    name = statement.target.id
                    env[name] = arithmetic(env.get(name), statement.op, value(statement.value, env))
                    pending.append(env)
                elif isinstance(statement, ast.For):
                    sequence = value(statement.iter, env)
                    if not isinstance(sequence, Sequence) or len(sequence.values) > 64:
                        raise Incomplete()
                    active = [env]
                    for item in sequence.values:
                        for state in active:
                            bind(statement.target, item, state)
                        active = block(statement.body, active)
                    pending.extend(block(statement.orelse, active))
                elif isinstance(statement, ast.If):
                    positive, negative = branch(statement.test, env)
                    pending.extend(block(statement.body, [positive]) if positive is not None else [])
                    pending.extend(block(statement.orelse, [negative]) if negative is not None else [])
                elif isinstance(statement, ast.Return):
                    result = value(statement.value, env) if statement.value is not None else None
                    if not isinstance(result, Strings):
                        raise Incomplete()
                    returned.extend(result.values)
                elif isinstance(statement, ast.Expr) and isinstance(value(statement.value, env), Strings):
                    pending.append(env)  # A docstring is a plain value.
                elif isinstance(statement, ast.Pass):
                    pending.append(env)
                else:
                    raise Incomplete()
            states = pending
        return states

    try:
        fallthrough = block(syntax.body, [environment])
    except (Incomplete, OverflowError, ValueError, TypeError):
        return None
    values = sorted(set(returned))
    return {'type': 'string', 'values': values} if not fallthrough and 0 < len(values) <= 64 else None
