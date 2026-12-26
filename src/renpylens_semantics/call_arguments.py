"""Expand proven positional/keyword packs in both Python AST formats."""
import ast
import copy

from .expressions import source
from .static_values import constant_value
from .runtime_compat import literal_node, string_types


def bind_call(call, parameters, receiver=None):
    """Bind an expanded call to a Python signature without evaluating values."""
    def name(argument):
        return argument if isinstance(argument, string_types) else getattr(argument, 'arg', getattr(argument, 'id', ''))
    positional = [name(item) for item in list(getattr(parameters, 'posonlyargs', ())) + list(parameters.args)]
    posonly = {name(item) for item in getattr(parameters, 'posonlyargs', ())}
    keyword_only = [name(item) for item in getattr(parameters, 'kwonlyargs', ())]
    vararg, kwarg = name(parameters.vararg), name(parameters.kwarg)
    arguments = ([receiver] if receiver is not None else []) + list(call.args)
    if len(arguments) > len(positional) and not vararg:
        return None
    bindings = dict(zip(positional, arguments))
    if vararg:
        bindings[vararg] = ast.Tuple(elts=arguments[len(positional):], ctx=ast.Load())
    extras, seen = [], set()
    for keyword in call.keywords:
        if keyword.arg is None or keyword.arg in seen:
            return None
        seen.add(keyword.arg)
        if keyword.arg in set(positional + keyword_only) - posonly:
            if keyword.arg in bindings:
                return None
            bindings[keyword.arg] = keyword.value
        elif kwarg:
            extras.append(keyword)
        else:
            return None
    if kwarg:
        bindings[kwarg] = ast.Dict(keys=[literal_node(item.arg) for item in extras], values=[item.value for item in extras])
    defaults = set(positional[len(positional) - len(parameters.defaults):])
    defaults.update(name(item) for item, value in zip(getattr(parameters, 'kwonlyargs', ()),
                                                    getattr(parameters, 'kw_defaults', ())) if value is not None)
    if any(item not in bindings and item not in defaults for item in positional + keyword_only):
        return None
    return bindings


def expand_call(registry, call, names, namespace, local_types):
    from .data_types import data_shape, finite_strings
    arguments, keywords = [], []
    def positional(node):
        if isinstance(node, (ast.Tuple, ast.List)):
            return list(node.elts)
        shape = data_shape(registry, node, names, namespace, local_types)
        if shape and shape.get('length') is not None:
            return [ast.parse('(%s)[%s]' % (source(node), index), mode='eval').body for index in range(shape['length'])]
        return None
    def mapping(node):
        if isinstance(node, ast.Dict):
            result = []
            for key, value in zip(node.keys, node.values):
                literal, known = constant_value(source(key)) if key is not None else (None, False)
                if not known and key is not None:
                    values = finite_strings(registry, key, names, namespace, local_types)
                    if values and len(values) == 1:
                        literal, known = values[0], True
                if not known or not isinstance(literal, string_types):
                    return None
                result.append(ast.keyword(arg=literal, value=value))
            return result
        shape = data_shape(registry, node, names, namespace, local_types)
        if shape and shape.get('closed_keys'):
            result = []
            for key in sorted(shape.get('items', {})):
                literal, known = constant_value(key)
                if not known or not isinstance(literal, string_types):
                    return None
                result.append(ast.keyword(arg=literal, value=ast.parse('(%s)[%s]' % (source(node), key), mode='eval').body))
            return result
        return None
    for node in call.args:
        if isinstance(node, getattr(ast, 'Starred', ())):
            pack = positional(node.value)
            if pack is None:
                return None
            arguments.extend(pack)
        else:
            arguments.append(node)
    if getattr(call, 'starargs', None) is not None:
        pack = positional(call.starargs)
        if pack is None:
            return None
        arguments.extend(pack)
    for keyword in call.keywords:
        if keyword.arg is None:
            pack = mapping(keyword.value)
            if pack is None:
                return None
            keywords.extend(pack)
        else:
            keywords.append(keyword)
    if getattr(call, 'kwargs', None) is not None:
        pack = mapping(call.kwargs)
        if pack is None:
            return None
        keywords.extend(pack)
    result = copy.copy(call)
    result.args, result.keywords = arguments, keywords
    if hasattr(call, 'starargs'):
        result.starargs, result.kwargs = None, None
    return result


def forward_sequence_pack(registry, call, names, namespace, local_types):
    """Keep a typed sequence intact for a function accepting only ``*args``.

    No fixed arity is needed to analyze iteration over that fresh tuple. Calls
    with positional formals still require ordinary argument expansion.
    """
    from .data_types import data_shape
    from .function_source import function_syntax
    import types
    if call.keywords or getattr(call, 'kwargs', None) is not None:
        return None
    if len(call.args) == 1 and isinstance(call.args[0], getattr(ast, 'Starred', ())):
        pack = call.args[0].value
    elif not call.args and getattr(call, 'starargs', None) is not None:
        pack = call.starargs
    else:
        return None
    if any(isinstance(node, ast.Name) and node.id in names for node in ast.walk(call.func)):
        fact = data_shape(registry, call.func, names, namespace, local_types)
        candidate = registry.callables.get(fact['type']) if fact else None
    else:
        candidate = registry.value(call.func, namespace)
    if type(candidate) is not types.FunctionType:
        return None
    syntax = function_syntax(candidate, registry.renpy)
    if (not isinstance(syntax, ast.FunctionDef) or syntax.args.args or getattr(syntax.args, 'posonlyargs', ())
            or not syntax.args.vararg):
        return None
    shape = data_shape(registry, pack, names, namespace, local_types)
    if not shape or shape['type'] != 'container' or shape.get('container_kind') != 'sequence':
        return None
    result = copy.copy(call)
    result.args = []
    if hasattr(result, 'starargs'):
        result.starargs = None
    result._sequence_pack = pack
    return result
