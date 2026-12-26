"""Small type facts from syntax and ordinary data, never game conversions."""
import ast
import types
from .expressions import source
from .static_values import constant_value
from .function_effects import scalar_types, string_types
from .runtime_compat import literal_node


SCALARS = frozenset(('number', 'string', 'none', 'scalar'))


def container_identity(shape):
    """Forget mutable contents while retaining the proven native container."""
    if not isinstance(shape, dict) or shape['type'] != 'container':
        return None
    result = {'type': 'container'}
    if 'container_kind' in shape:
        result['container_kind'] = shape['container_kind']
    if shape.get('immutable'):
        result['immutable'] = True
        if 'length' in shape:
            result['length'] = shape['length']
    return result


def plain_equality_shape(registry, shape):
    """Whether equality on this data can avoid game-defined comparison hooks."""
    if not shape or shape.get('comparison_unknown'):
        return False
    if shape['type'] in SCALARS:
        return True
    if shape['type'].startswith('class:'):
        from .runtime_compat import static_attribute
        cls = registry.class_types.get(shape['type'])
        return cls is not None and all(static_attribute(cls, name, None) is static_attribute(object, name, None)
                                       for name in ('__eq__', '__ne__', '__cmp__'))
    if shape['type'] == 'container':
        if shape.get('empty') and not shape.get('runtime_empty'):
            return True
        if shape.get('container_kind') == 'dict' and not plain_equality_shape(registry, shape.get('key')):
            return False
        if plain_equality_shape(registry, shape.get('element')):
            return True
        items = shape.get('items', {})
        return ((shape.get('closed_items') or shape.get('length') == len(items)) and bool(items)
                and all(plain_equality_shape(registry, item) for item in items.values()))
    return False


def merge_shapes(shapes):
    if not shapes or any(shape is None for shape in shapes):
        return None
    kinds = set(shape['type'] for shape in shapes)
    if all(kind.startswith('callable:') or kind == 'callable-set' for kind in kinds):
        choices = sorted(set(tag for shape in shapes for tag in
                             (shape['choices'] if shape['type'] == 'callable-set' else [shape['type']])))
        return {'type': choices[0]} if len(choices) == 1 else {'type': 'callable-set', 'choices': choices}
    if kinds == {'optional'}:
        if any('value' not in shape for shape in shapes):
            return None
        return {'type': 'optional', 'value': merge_shapes([shape['value'] for shape in shapes])}
    if 'none' in kinds and kinds - {'none'} and all(kind == 'container' or kind.startswith('class:') for kind in kinds - {'none'}):
        return {'type': 'optional', 'value': merge_shapes([shape for shape in shapes if shape['type'] != 'none'])}
    if len(kinds) != 1:
        return {'type': 'scalar'} if kinds <= SCALARS else None
    result = {'type': shapes[0]['type']}
    if all(shape.get('immutable') for shape in shapes):
        result['immutable'] = True
    if result['type'] == 'statement-target':
        result['targets'] = sorted(set(target for shape in shapes for target in shape['targets']))
    if all('truth' in shape for shape in shapes) and len(set(shape['truth'] for shape in shapes)) == 1:
        result['truth'] = shapes[0]['truth']
    if all('values' in shape for shape in shapes):
        result['values'] = sorted(set(value for shape in shapes for value in shape['values']))
    if result['type'] == 'container':
        if any(shape.get('comparison_unknown') for shape in shapes):
            result['comparison_unknown'] = True
        if any('runtime_empty' in shape for shape in shapes):
            result['runtime_empty'] = any(shape.get('runtime_empty') for shape in shapes)
        if all(shape.get('closed_keys') for shape in shapes):
            result['closed_keys'] = True
        if all(shape.get('closed_items') for shape in shapes):
            result['closed_items'] = True
        lengths = set(shape.get('length') for shape in shapes)
        if len(lengths) == 1 and None not in lengths:
            result['length'] = next(iter(lengths))
        populated = [shape for shape in shapes if not shape.get('empty')]
        result['empty'] = not populated
        result['element'] = merge_shapes([shape.get('element') for shape in populated])
        result['key'] = merge_shapes([shape.get('key') for shape in populated])
        keys = set(key for shape in shapes for key in shape.get('items', {}))
        result['items'] = {key: merge_shapes([shape['items'][key] for shape in populated if key in shape.get('items', {})]) for key in keys}
        categories = set(shape.get('container_kind') for shape in shapes)
        if len(categories) == 1:
            result['container_kind'] = next(iter(categories))
    if result['type'].startswith('class:'):
        if all(shape.get('fields_known') for shape in shapes):
            result['fields_known'] = True
        defaults = {name: value for shape in shapes for name, value in shape.get('field_defaults', {}).items()}
        if result.get('fields_known') and defaults:
            fields = set(name for shape in shapes for name in shape.get('fields', {}))
            result['field_defaults'] = defaults
            result['fields'] = {}
            for name in fields:
                values = [shape.get('fields', {}).get(name, defaults.get(name)) for shape in shapes]
                present = [value for value in values if not value or value['type'] != 'absent-attribute']
                result['fields'][name] = merge_shapes(present) if present else {'type': 'absent-attribute'}
        else:
            fields = set(shapes[0].get('fields', {}))
            for shape in shapes[1:]:
                fields &= set(shape.get('fields', {}))
            result['fields'] = {name: merge_shapes([shape['fields'][name] for shape in shapes]) for name in fields}
    return result


def dictionary_mutation_shape(registry, current, call, names=(), namespace=None, local_types=None):
    """Transfer native dictionary clear/update without changing runtime data."""
    if (not current or current['type'] != 'container' or current.get('container_kind') != 'dict'
            or not isinstance(call.func, ast.Attribute)):
        return None
    if call.func.attr == 'clear' and not call.args and not call.keywords:
        return {'type': 'container', 'container_kind': 'dict', 'empty': True,
                'closed_keys': True, 'items': {}, 'element': None, 'key': None}
    if call.func.attr != 'update' or len(call.args) > 1 or any(item.arg is None for item in call.keywords):
        return None
    if (not current.get('empty') and (not current.get('key') or current['key']['type'] not in SCALARS)):
        return None
    added = []
    if call.args:
        incoming = data_shape(registry, call.args[0], names, namespace, local_types)
        if (not incoming or incoming['type'] != 'container' or incoming.get('container_kind') != 'dict'
                or not incoming.get('closed_keys')):
            return None
        added.append(incoming)
    if call.keywords:
        literal = ast.Dict(keys=[literal_node(item.arg) for item in call.keywords],
                           values=[item.value for item in call.keywords])
        added.append(data_shape(registry, literal, names, namespace, local_types))
    items = dict(current.get('items', {}))
    for incoming in added:
        items.update(incoming.get('items', {}))
    populated = [shape for shape in [current] + added if not shape.get('empty') or shape.get('runtime_empty')]
    result = {'type': 'container', 'container_kind': 'dict',
              'empty': all(shape.get('empty') for shape in [current] + added),
              'closed_keys': current.get('closed_keys', False), 'items': items,
              'key': merge_shapes([shape.get('key') for shape in populated]),
              'element': merge_shapes([shape.get('element') for shape in populated])}
    if current.get('runtime_empty'):
        result['runtime_empty'] = True
    return result


def sequence_concat_shape(left, right):
    """Native sequence addition copies elements without comparing them."""
    shapes = (left, right)
    if not all(shape and shape['type'] == 'container' and
               shape.get('container_kind') == 'sequence' for shape in shapes):
        return None
    populated = [shape for shape in shapes if not shape.get('empty') or shape.get('runtime_empty')]
    return {'type': 'container', 'container_kind': 'sequence',
            'empty': all(shape.get('empty') for shape in shapes),
            'runtime_empty': any(shape.get('runtime_empty') for shape in shapes),
            'comparison_unknown': any(shape.get('comparison_unknown') for shape in shapes),
            'element': merge_shapes([shape.get('element') for shape in populated]),
            'items': {}, 'key': None}


def addition_shape(left, right):
    concatenated = sequence_concat_shape(left, right)
    if concatenated:
        return concatenated
    if not left or not right:
        return None
    first, second = left['type'], right['type']
    if first in ('native-date', 'native-datetime', 'native-duration') and second == 'native-duration':
        return {'type': first}
    if first in ('number', 'none') and second in ('number', 'none'):
        return {'type': 'number'}
    if first == 'string' and second in SCALARS or second == 'string' and first in SCALARS:
        return {'type': 'string'}
    return None


def runtime_shape(registry, value, active=()):
    if active:
        return _runtime_shape(registry, value, active)
    cache = registry.runtime_shape_cache
    key = id(value)
    if key not in cache:
        cache[key] = (value, _runtime_shape(registry, value, active))
    shape = cache[key][1]
    inferred = registry.class_field_shapes.get(shape['type'], {}) if shape else {}
    if inferred:
        fields = dict(shape.get('fields', {}))
        for name in set(fields) & set(inferred):
            fields[name] = merge_shapes([fields[name], inferred[name]])
        return dict(shape, fields=fields)
    return shape


def _runtime_shape(registry, value, active):
    """Inspect plain data and ordinary instance dictionaries, without hooks."""
    from .function_effects import plain_container, plain_scalar
    from .runtime_compat import static_attribute, plain_class
    import types
    import datetime
    from .engine_contracts import native_regex_pattern
    if native_regex_pattern(value):
        return {'type': 'native-regex-pattern'}
    if type(value) is datetime.datetime and value.tzinfo is None:
        return {'type': 'native-datetime'}
    if type(value) is datetime.date:
        return {'type': 'native-date'}
    if type(value) is datetime.timedelta:
        return {'type': 'native-duration'}
    if type(value) in (types.FunctionType, types.BuiltinFunctionType) or value is object.__setattr__:
        return {'type': registry.callable_type(value)}
    if plain_class(value):
        tag = registry.class_type(value).replace('class:', 'class-object:', 1)
        registry.class_types[tag] = value
        return {'type': tag}
    if type(value) is types.ModuleType and value.__name__ == 'math' and type(vars(value).get('sin')) is types.BuiltinFunctionType and value.sin.__module__ == 'math':
        return {'type': 'native-module:math'}
    if type(value) is types.ModuleType and value.__name__ == 'calendar':
        from .engine_contracts import native_function
        if native_function(vars(value).get('monthrange'), 'monthrange', ('calendar',)):
            return {'type': 'native-module:calendar'}
    if plain_scalar(value):
        return {'type': 'none' if value is None else 'string' if isinstance(value, string_types) else 'number'}
    # Some stores contain deeply nested script/catalog data. Type inference
    # only needs a bounded shape; deeper members remain unknown.
    if id(value) in active or len(active) >= 32:
        return None
    active = active + (id(value),)
    if plain_container(value):
        mapping = isinstance(value, dict)
        values = list(dict.values(value)) if mapping else list(value)
        shapes = [_runtime_shape(registry, item, active) for item in values]
        # Homogeneous maps retain their common value shape; heterogeneous
        # records also retain scalar keys for precise indexing.
        element = merge_shapes(shapes)
        if not mapping and values and len(values) <= 64 and all(isinstance(item, string_types) for item in values):
            element = {'type': 'string', 'values': sorted(set(values))}
        keys = list(dict.keys(value)) if mapping else list(range(len(values)))
        items = {repr(key): shape for key, shape in zip(keys, shapes)
                 if plain_scalar(key) and shape != element}
        key_shape = merge_shapes([_runtime_shape(registry, key, active) for key in keys]) if mapping else None
        if key_shape and key_shape['type'] == 'string':
            key_shape['values'] = sorted(keys)
        result = {'type': 'container', 'container_kind': 'dict' if mapping else 'sequence',
                # Retain the absent element schema without treating a mutable
                # store collection's startup emptiness as a branch constant.
                'empty': not values, 'runtime_empty': not values and type(value) is not tuple,
                'element': element, 'items': items,
                'key': key_shape}
        if type(value) is tuple:
            result.update(immutable=True, length=len(value), closed_items=True)
        return result
    tag = registry.object_type(value)
    if tag:
        cls = type(value)
        descriptor = static_attribute(cls, '__dict__', None)
        fields = descriptor.__get__(value, cls) if type(descriptor) in (types.GetSetDescriptorType, types.MemberDescriptorType) else {}
        members = dict(fields)
        for base in reversed(cls.__mro__):
            for name, item in vars(base).items():
                if name not in fields and (plain_scalar(item) or plain_container(item)):
                    members[name] = item
        return {'type': tag, 'fields': {name: _runtime_shape(registry, item, active)
                for name, item in members.items() if plain_scalar(item) or plain_container(item)}}
    return None


def iterable_shape(shape):
    if not shape:
        return None
    if shape['type'] == 'optional':
        # Iterating None raises before entering the body; every successful
        # iteration still has the container's element type.
        return iterable_shape(shape['value'])
    if shape['type'] == 'range':
        return {'type': 'number'}
    if shape['type'] == 'string':
        return {'type': 'string'}
    if shape['type'] == 'container':
        element = shape.get('key') if shape.get('container_kind') == 'dict' else shape.get('element')
        return dict(element, comparison_unknown=True) if element and shape.get('comparison_unknown') else element
    return None


def bind_shape(target, shape, local_types):
    if isinstance(target, ast.Name):
        local_types[target.id] = shape
    elif isinstance(target, (ast.Tuple, ast.List)):
        for index, item in enumerate(target.elts):
            part = (shape.get('items', {}).get(repr(index), shape.get('element'))
                    if shape and shape['type'] == 'container' else None)
            bind_shape(item, part, local_types)


def finite_strings(registry, node, names=(), namespace=None, local_types=None):
    literal, known = registry.constant_argument(node, tuple(set(names) | set(local_types or {})), namespace)
    if known and isinstance(literal, string_types):
        return [literal]
    if isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords and not any(
            isinstance(part, ast.Name) and (part.id in names or part.id in (local_types or {})) for part in ast.walk(node.func)):
        from .engine_contracts import native_function
        candidate = registry.value(node.func, namespace)
        marker = native_function(candidate, '_', ('renpy.minstore',))
        legacy = native_function(candidate, '_', (), '00obsolete.rpy')
        if marker or legacy:
            texts = finite_strings(registry, node.args[0], names, namespace, local_types)
            if marker or not texts:
                return texts
            from .function_effects import plain_container
            config = vars(registry.renpy.config)
            translations, aliases = config.get('translations'), config.get('old_names', {})
            if translations is None:
                return texts
            if not (isinstance(translations, dict) and plain_container(translations)
                    and isinstance(aliases, dict) and plain_container(aliases)):
                return None
            values = set(texts)
            for text in texts:
                alias = dict.get(aliases, text)
                if alias is not None and not isinstance(alias, string_types):
                    return None
                for key in (text, alias):
                    if key is not None and key in translations:
                        value = dict.__getitem__(translations, key)
                        if not isinstance(value, string_types):
                            return None
                        values.add(value)
            return sorted(values) if len(values) <= 64 else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = finite_strings(registry, node.left, names, namespace, local_types)
        right = finite_strings(registry, node.right, names, namespace, local_types)
        return [a + b for a in left for b in right] if left and right and len(left) * len(right) <= 64 else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        receivers = finite_strings(registry, node.func.value, names, namespace, local_types)
        if receivers and not node.keywords:
            method = node.func.attr
            if method in ('lower', 'upper', 'title', 'capitalize', 'swapcase') and not node.args:
                return sorted(set(getattr(value, method)() for value in receivers))
            if method == 'format':
                import itertools
                import string
                arguments = [finite_strings(registry, argument, names, namespace, local_types) for argument in node.args]
                size = len(receivers)
                for values in arguments:
                    size *= len(values) if values else 0
                if 0 < size <= 64:
                    # Only plain positional fields: no attribute/index lookup,
                    # nested format specs or user-defined conversions.
                    try:
                        if all(field is None or (not field or field.isdigit()) and not spec and conversion in (None, 's')
                               for template in receivers for _, field, spec, conversion in string.Formatter().parse(template)):
                            return sorted(set(template.format(*values) for template in receivers
                                              for values in itertools.product(*arguments)))
                    except (ValueError, IndexError, KeyError):
                        return None
    shape = data_shape(registry, node, names, namespace, local_types)
    return shape.get('values') if shape and shape['type'] == 'string' else None


def proven_truth(registry, node, names=(), namespace=None, local_types=None):
    """Truth from literal/type facts, without reading mutable values as constants."""
    value, known = constant_value(source(node))
    if known and type(value) in scalar_types:
        return bool(value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        value = proven_truth(registry, node.operand, names, namespace, local_types)
        return not value if value is not None else None
    if isinstance(node, ast.BoolOp):
        values = [proven_truth(registry, item, names, namespace, local_types) for item in node.values]
        if isinstance(node.op, ast.And):
            return False if False in values else True if all(value is True for value in values) else None
        return True if True in values else False if all(value is False for value in values) else None
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Is, ast.IsNot)):
        left = data_shape(registry, node.left, names, namespace, local_types)
        right = data_shape(registry, node.comparators[0], names, namespace, local_types)
        if left and right and 'none' in (left['type'], right['type']):
            other = right if left['type'] == 'none' else left
            # A merged scalar may include None as well as strings/numbers.
            if other['type'] not in ('optional', 'scalar'):
                same = other['type'] == 'none'
                return same if isinstance(node.ops[0], ast.Is) else not same
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
        left = finite_strings(registry, node.left, names, namespace, local_types)
        right = finite_strings(registry, node.comparators[0], names, namespace, local_types)
        if left and right:
            same = True if len(left) == len(right) == 1 and left == right else False if set(left).isdisjoint(right) else None
            if same is not None:
                return same if isinstance(node.ops[0], ast.Eq) else not same
    shape = data_shape(registry, node, names, namespace, local_types)
    if shape:
        if 'truth' in shape:
            return shape['truth']
        if shape['type'] == 'none' or shape.get('empty') and not shape.get('runtime_empty'):
            return False
        if shape['type'] == 'string' and shape.get('values'):
            truths = {bool(value) for value in shape['values']}
            if len(truths) == 1:
                return truths.pop()
    return None


def data_shape(registry, node, names=(), namespace=None, local_types=None):
    local_types = local_types or {}
    if isinstance(node, ast.Lambda):
        return local_types.get('$lambda:' + source(node))
    if type(node).__name__ in ('Name', 'NameConstant', 'Constant'):
        literal, known = constant_value(source(node))
        if known and type(literal) is bool:
            return {'type': 'number', 'truth': literal}
    if isinstance(node, ast.Name) and node.id in local_types:
        fact = local_types[node.id]
        return fact if isinstance(fact, dict) or fact is None else {'type': fact}
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return addition_shape(
            data_shape(registry, node.left, names, namespace, local_types),
            data_shape(registry, node.right, names, namespace, local_types))
    if isinstance(node, ast.IfExp):
        truth = proven_truth(registry, node.test, names, namespace, local_types)
        if truth is not None:
            return data_shape(registry, node.body if truth else node.orelse, names, namespace, local_types)
        return merge_shapes([data_shape(registry, item, names, namespace, local_types) for item in (node.body, node.orelse)])
    if isinstance(node, ast.BoolOp):
        shapes = []
        for index, value in enumerate(node.values):
            shape = data_shape(registry, value, names, namespace, local_types)
            if shape is None:
                return None
            if index == len(node.values) - 1:
                shapes.append(shape)
                break
            literal, known = constant_value(source(value))
            false_only = shape['type'] == 'none' or shape.get('empty') and not shape.get('runtime_empty') or known and not literal
            true_only = known and bool(literal)
            if shape['type'] == 'string' and shape.get('values'):
                false_only = false_only or not any(shape['values'])
                true_only = true_only or all(shape['values'])
            if isinstance(node.op, ast.Or):
                if not false_only:
                    shapes.append(shape['value'] if shape['type'] == 'optional' else shape)
                if true_only:
                    break
            else:
                if not true_only:
                    shapes.append({'type': 'none'} if shape['type'] == 'optional' else shape)
                if false_only:
                    break
        return merge_shapes(shapes)
    if isinstance(node, ast.Attribute):
        text = source(node)
        if text in local_types:
            fact = local_types[text]
            return fact if isinstance(fact, dict) or fact is None else {'type': fact}
        parent = data_shape(registry, node.value, names, namespace, local_types)
        if parent and parent['type'] == 'optional':
            parent = parent['value']
        if parent and parent['type'] in ('native-date', 'native-datetime') and node.attr in (
                'year', 'month', 'day', 'hour', 'minute', 'second', 'microsecond', 'fold'):
            if parent['type'] == 'native-datetime' or node.attr in ('year', 'month', 'day'):
                return {'type': 'number'}
        if parent and parent['type'] in ('native-module:math', 'native-module:calendar'):
            import sys
            return runtime_shape(registry, vars(sys.modules[parent['type'].split(':', 1)[1]]).get(node.attr))
        if parent and node.attr in parent.get('fields', {}):
            shape = parent['fields'][node.attr]
            if shape and shape['type'] == 'absent-attribute':
                return None
            # These fields describe this instance after its constructor or a
            # proven method call. Other instances' mutations cannot widen it.
            if parent.get('fields_known'):
                return shape
            # A freshly assigned empty field belongs to this instance. Shapes
            # learned from mutations of other instances cannot populate it.
            if shape and shape['type'] == 'container' and shape.get('empty') and not shape.get('runtime_empty'):
                return shape
            inferred = registry.class_field_shapes.get(parent['type'], {}).get(node.attr)
            return merge_shapes([shape, inferred]) if inferred else shape
        cls = registry.class_types.get(parent['type']) if parent else None
        if cls:
            from .runtime_compat import static_attribute
            member = static_attribute(cls, node.attr, None)
            if parent['type'].startswith('class-object:') and node.attr == '__name__' and member is vars(type)['__name__']:
                return {'type': 'string', 'values': [member.__get__(cls, type(cls))]}
            if parent['type'].startswith('class:') and node.attr == '__class__' and member is vars(object)['__class__']:
                tag = parent['type'].replace('class:', 'class-object:', 1)
                registry.class_types[tag] = cls
                return {'type': tag}
            if type(member) is staticmethod or type(member) is classmethod and parent['type'].startswith('class-object:'):
                member = member.__func__
            if type(member) is property:
                effect = registry.property_effect(node, names, namespace=namespace, local_types=local_types)
                if effect and effect.reason.startswith('function:'):
                    return registry.summaries[effect.reason[9:]].get('return_shape')
                return None
            return runtime_shape(registry, member) if member is not None else None
        if any(isinstance(item, ast.Name) and (item.id in names or item.id in local_types) for item in ast.walk(node)):
            return None
        from .engine_contracts import native_function
        from .runtime_compat import static_attribute
        receiver = registry.value(node.value, namespace)
        cls = type(receiver)
        if cls.__module__ == 'renpy.persistent' and cls.__name__ == 'Persistent' and native_function(
                static_attribute(cls, '__getattr__', None), '__getattr__', ('renpy.persistent',)):
            # Native Persistent returns None for a missing ordinary field.
            # Read through the static accessor so game descriptors stay opaque.
            marker = object()
            value = static_attribute(receiver, node.attr, marker)
            if value is marker and not (node.attr.startswith('__') and node.attr.endswith('__')):
                return {'type': 'none'}
            if value is None:
                return {'type': 'none'}
    if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
        values = node.values if isinstance(node, ast.Dict) else node.elts
        shapes = [data_shape(registry, item, names, namespace, local_types) for item in values]
        literals = [constant_value(source(item)) for item in values]
        # Keep each literal's own value as well as the shared element union.
        # Finite-key indexing must not discard the source strings needed by
        # bounded eval analysis when it selects an individual dictionary item.
        shapes = [dict(shape, values=[value]) if shape and shape['type'] in ('string', 'number')
                  and known and type(value) in scalar_types and value is not None else shape
                  for shape, (value, known) in zip(shapes, literals)]
        element = merge_shapes(shapes)
        if isinstance(node, ast.Dict):
            keys = [constant_value(source(key)) for key in node.keys]
            items = {repr(key): shape for (key, known), shape in zip(keys, shapes) if known}
        else:
            items = {repr(index): shape for index, shape in enumerate(shapes)} if any(shape != element for shape in shapes) else {}
        result = {'type': 'container', 'container_kind': 'dict' if isinstance(node, ast.Dict) else 'sequence',
                'empty': not values, 'element': element, 'items': items,
                'key': merge_shapes([data_shape(registry, key, names, namespace, local_types) for key in node.keys]) if isinstance(node, ast.Dict) else None}
        if isinstance(node, (ast.List, ast.Tuple)) and items:
            result['closed_items'] = True
        if isinstance(node, ast.Dict) and all(known for key, known in keys):
            result['closed_keys'] = True
            if keys and all(isinstance(key, string_types) for key, known in keys):
                result['key'] = {'type': 'string', 'values': sorted(key for key, known in keys)}
        if isinstance(node, (ast.List, ast.Tuple)):
            result['length'] = len(values)
        if isinstance(node, ast.Tuple):
            result['immutable'] = True
        return result
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        facts = dict(local_types)
        scoped_names = set(names)
        empty = False
        runtime_empty = False
        for generator in node.generators:
            parent = data_shape(registry, generator.iter, tuple(scoped_names), namespace, facts)
            empty = empty or bool(parent and parent.get('empty'))
            runtime_empty = runtime_empty or bool(parent and parent.get('runtime_empty'))
            bind_shape(generator.target, iterable_shape(parent), facts)
            scoped_names.update(item.id for item in ast.walk(generator.target) if isinstance(item, ast.Name))
        element = data_shape(registry, node.value if isinstance(node, ast.DictComp) else node.elt,
                             tuple(scoped_names), namespace, facts)
        return {'type': 'container', 'container_kind': 'dict' if isinstance(node, ast.DictComp) else 'sequence',
                'element': element, 'empty': empty, 'runtime_empty': runtime_empty}
    if isinstance(node, ast.Subscript):
        parent = data_shape(registry, node.value, names, namespace, local_types)
        index = node.slice.value if type(node.slice).__name__ == 'Index' else node.slice
        if parent and parent['type'] == 'container':
            parts = (index.lower, index.upper, index.step) if isinstance(index, ast.Slice) else (index,)
            if not all(part is None or data_type(registry, part, names, namespace, local_types) in SCALARS for part in parts):
                return None
            if isinstance(index, ast.Slice):
                result = dict(parent, items={})
                result.pop('length', None)
                return result
            key, known = constant_value(source(index))
            keys = [key] if known else finite_strings(registry, index, names, namespace, local_types)
            element = (merge_shapes([parent.get('items', {}).get(repr(key), parent.get('element')) for key in keys])
                       if keys else parent.get('element'))
            return dict(element, comparison_unknown=True) if element and parent.get('comparison_unknown') else element
        return None
    if isinstance(node, ast.Call):
        from .function_registry import builtins
        from .engine_contracts import native_function
        shadowed = any(isinstance(item, ast.Name) and (item.id in names or item.id in local_types) for item in ast.walk(node.func))
        candidate = None if shadowed else registry.value(node.func, namespace)
        from .engine_contracts import native_float_random, native_context_shape
        context = native_context_shape(registry, candidate, node)
        if context:
            return context
        if native_float_random(registry, candidate, node, names, namespace, local_types):
            return {'type': 'number'}
        random_function = getattr(candidate, '__func__', getattr(candidate, 'im_func', None)) if type(candidate) is types.MethodType else candidate
        if (any(native_function(random_function, name, ('random', 'renpy.revertable', 'renpy.python'))
                for name in ('randint', 'randrange', 'getrandbits'))
                and all(data_type(registry, argument, names, namespace, local_types) == 'number'
                        for argument in list(node.args) + [keyword.value for keyword in node.keywords])):
            # These native APIs return an integer on successful continuation.
            # Plain numeric arguments exclude game conversion hooks. Verify
            # native RNG dispatch too: instances may replace _randbelow or
            # randrange with game callbacks. Argument effects stay separate.
            from .engine_contracts import native_shuffle
            from .runtime_compat import static_attribute
            receiver = (getattr(candidate, '__self__', getattr(candidate, 'im_self', None))
                        if type(candidate) is types.MethodType else
                        registry.value(node.func.value, namespace) if isinstance(node.func, ast.Attribute) else None)
            if (native_shuffle(static_attribute(receiver, 'shuffle', None), receiver)
                    and (random_function.__name__ != 'randint'
                         or native_function(static_attribute(receiver, 'randrange', None), 'randrange', ('random',)))):
                effect = registry.resolve_call(node, names, namespace=namespace, local_types=local_types)
                if effect and effect.reason == 'native-random-value':
                    return {'type': 'number'}
        if native_function(candidate, 'list_files', ('renpy.exports', 'renpy.exports.loaderexports')):
            effect = registry.resolve_call(node, names, namespace=namespace, local_types=local_types)
            if effect and effect.reason == 'native-resource-file-list':
                return {'type': 'container', 'container_kind': 'sequence', 'element': {'type': 'string'}}
        if native_function(candidate, '_', ('renpy.minstore',)) and len(node.args) == 1 and not node.keywords and getattr(node, 'starargs', None) is None and getattr(node, 'kwargs', None) is None:
            # The native translation marker returns its argument unchanged;
            # translation happens later when the text is displayed.
            return data_shape(registry, node.args[0], names, namespace, local_types)
        if native_function(candidate, '_', (), '00obsolete.rpy') and len(node.args) == 1 and not node.keywords and getattr(node, 'starargs', None) is None and getattr(node, 'kwargs', None) is None:
            from .function_effects import plain_container
            translations = vars(registry.renpy.config).get('translations')
            argument = data_shape(registry, node.args[0], names, namespace, local_types)
            if translations is None:
                return argument
            if isinstance(translations, dict) and plain_container(translations):
                # Older engines translate immediately through this table.
                # Include the unchanged fallback and every translated value.
                table = runtime_shape(registry, translations)
                return argument if table['empty'] else merge_shapes([argument, table['element']])
        native_dict = (type(candidate) is type and candidate.__module__ in ('renpy.revertable', 'renpy.python') and
                       candidate.__name__ == 'RevertableDict')
        if (candidate is builtins.dict or native_dict or
                native_function(candidate, 'revertable_dict', ('renpy.revertable', 'renpy.python'))) and not node.args and not node.keywords and getattr(node, 'starargs', None) is None and getattr(node, 'kwargs', None) is None:
            # Keep the same shape as an empty dictionary literal, so later
            # indexed writes and queries retain their local container type.
            return {'type': 'container', 'container_kind': 'dict', 'empty': True,
                    'element': None, 'items': {}, 'key': None}
        if candidate is builtins.type and len(node.args) == 1 and not node.keywords:
            parent = data_shape(registry, node.args[0], names, namespace, local_types)
            if parent and parent['type'].startswith('class:'):
                tag = parent['type'].replace('class:', 'class-object:', 1)
                registry.class_types[tag] = registry.class_types[parent['type']]
                return parent.get('fields', {}).get('__class__') or {'type': tag}
            return None
        if native_function(candidate, 'py_eval', ('renpy.python',)) and len(node.args) == 1 and not node.keywords:
            texts = finite_strings(registry, node.args[0], names, namespace, local_types)
            if texts:
                try:
                    expressions = [ast.parse(text, mode='eval').body for text in texts]
                except SyntaxError:
                    return None
                # py_eval without explicit namespaces reads Ren'Py's store,
                # not the caller's Python locals or module globals.
                if all(isinstance(expression, (ast.Name, ast.Attribute)) and not any(
                        isinstance(part, (ast.Call, ast.Subscript)) for part in ast.walk(expression)) for expression in expressions):
                    return merge_shapes([data_shape(registry, expression) for expression in expressions])
        from .engine_contracts import native_calendar_query
        calendar = native_calendar_query(candidate, node)
        if calendar:
            return {'type': calendar}
        if candidate is builtins.callable and len(node.args) == 1 and not node.keywords:
            parent = data_shape(registry, node.args[0], names, namespace, local_types)
            result = {'type': 'number'}
            if parent and parent['type'] in SCALARS | frozenset(('container', 'range')):
                result['truth'] = False
            elif parent and (parent['type'].startswith('callable:') or parent['type'] in ('callable-set',)):
                result['truth'] = True
            return result
        if candidate is builtins.isinstance and len(node.args) == 2 and not node.keywords:
            from .engine_contracts import native_effect
            effect = native_effect(registry, candidate, node, names, '', namespace, local_types)
            if effect and effect.kind == 'value':
                kind = data_type(registry, node.args[0], names, namespace, local_types)
                classes = registry.value(node.args[1], namespace)
                classes = classes if type(classes) is tuple else (classes,)
                from .engine_contracts import plain_instance_class
                shape = data_shape(registry, node.args[0], names, namespace, local_types)
                optional = shape and shape['type'] == 'optional'
                instance = plain_instance_class(registry, shape['value'] if optional else shape)
                if instance is not None:
                    checks = [issubclass(instance, classes)]
                    if optional:
                        checks.append(issubclass(type(None), classes))
                    return dict(type='number', **({'truth': checks[0]} if len(set(checks)) == 1 else {}))
                possibilities = [item for item in scalar_types if
                    kind == 'scalar' or kind == 'none' and item is type(None) or
                    kind == 'string' and issubclass(item, string_types) or
                    kind == 'number' and item is not type(None) and not issubclass(item, string_types)]
                checks = [True if issubclass(item, classes) else
                          None if any(issubclass(cls, item) for cls in classes) else False for item in possibilities]
                result = {'type': 'number'}
                if checks and None not in checks and len(set(checks)) == 1:
                    result['truth'] = checks[0]
                return result
        from .engine_contracts import native_regex_substitution, native_regex_query, native_iterator_query
        regex = (native_regex_substitution(registry, node, names, namespace, local_types)
                 or native_regex_query(registry, candidate, node, names, namespace, local_types))
        if regex:
            return regex
        if any(native_function(candidate, name, ('re',)) for name in ('match', 'search', 'fullmatch')):
            return None
        iterator = native_iterator_query(registry, candidate, node, names, namespace, local_types)
        if iterator:
            return iterator
        function_shape = data_shape(registry, node.func, names, namespace, local_types) if not isinstance(node.func, ast.Call) else None
        if candidate is builtins.filter and len(node.args) == 2 and not node.keywords:
            parent = data_shape(registry, node.args[1], names, namespace, local_types)
            if parent and parent['type'] in ('container', 'string', 'range'):
                return {'type': 'container', 'container_kind': 'sequence', 'element': iterable_shape(parent),
                        'empty': bool(parent.get('empty')), 'runtime_empty': bool(parent.get('runtime_empty'))}
        if candidate is builtins.map and len(node.args) == 2 and not node.keywords:
            parent = data_shape(registry, node.args[1], names, namespace, local_types)
            element = iterable_shape(parent)
            if parent and parent['type'] in ('container', 'string', 'range') and element:
                key = '__renpylens_callback_element'
                callback = ast.Call(func=node.args[0], args=[ast.Name(id=key, ctx=ast.Load())], keywords=[])
                result = data_shape(registry, callback, tuple(names) + (key,), namespace,
                                    dict(local_types, **{key: element}))
                if result:
                    return {'type': 'container', 'container_kind': 'sequence', 'element': result,
                            'empty': bool(parent.get('empty')), 'runtime_empty': bool(parent.get('runtime_empty'))}
        if function_shape and function_shape['type'].startswith('callable:'):
            candidate = registry.callables[function_shape['type']]
        if function_shape and function_shape['type'].startswith('class-object:'):
            candidate = registry.class_types[function_shape['type']]
        from .engine_contracts import native_calendar_value
        calendar = native_calendar_value(registry, candidate, node, names, namespace, local_types)
        if calendar:
            return calendar
        if function_shape and function_shape['type'] == 'callable-set':
            key = '__renpylens_return_callable'
            alternatives = []
            for tag in function_shape['choices']:
                bound = ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=node.args, keywords=node.keywords)
                alternatives.append(data_shape(registry, bound, tuple(names) + (key,), namespace,
                                               dict(local_types, **{key: {'type': tag}})))
            return merge_shapes(alternatives)
        if candidate is builtins.getattr and 2 <= len(node.args) <= 3 and not node.keywords:
            from .engine_contracts import native_effect
            read = native_effect(registry, candidate, node, names, '', namespace, local_types)
            member, known = registry.constant_argument(node.args[1], names, namespace)
            if read and read.reason == 'native-namespace-read' and known and isinstance(member, string_types):
                attribute = ast.Attribute(value=node.args[0], attr=member, ctx=ast.Load())
                result = runtime_shape(registry, registry.value(attribute, namespace))
                if len(node.args) == 2:
                    return result
                fallback = data_shape(registry, node.args[2], names, namespace, local_types) if len(node.args) == 3 else {'type': 'none'}
                return merge_shapes([result, fallback])
            members = finite_strings(registry, node.args[1], names, namespace, local_types)
            if read and read.reason == 'native-namespace-read' and members:
                return merge_shapes([runtime_shape(registry, registry.value(
                    ast.Attribute(value=node.args[0], attr=member, ctx=ast.Load()), namespace)) for member in members])
        if isinstance(node.func, ast.Attribute):
            parent = data_shape(registry, node.func.value, names, namespace, local_types)
            method = node.func.attr
            if parent and parent['type'] == 'string' and method in ('split', 'rsplit', 'startswith', 'endswith', 'join'):
                effect = registry.resolve_call(node, names, namespace=namespace, local_types=local_types)
                if effect and effect.reason == 'plain-string-operation':
                    if method in ('startswith', 'endswith'):
                        return {'type': 'number'}
                    if method == 'join':
                        return {'type': 'string'}
                    return {'type': 'container', 'container_kind': 'sequence', 'element': {'type': 'string'}}
            if parent and parent['type'] == 'container':
                if method == 'pop' and not node.args and not node.keywords and parent.get('container_kind') in ('sequence', 'set'):
                    return parent.get('element')
                if method in ('index', 'count'):
                    effect = registry.resolve_call(node, names, namespace=namespace, local_types=local_types)
                    if effect and effect.reason == 'plain-container-query':
                        return {'type': 'number'}
                if method == 'get' and 1 <= len(node.args) <= 2 and not node.keywords:
                    key, known = constant_value(source(node.args[0]))
                    candidates = [key] if known else finite_strings(registry, node.args[0], names, namespace, local_types)
                    result = (merge_shapes([parent.get('items', {}).get(repr(key), parent.get('element')) for key in candidates])
                              if candidates else parent.get('element'))
                    fallback = data_shape(registry, node.args[1], names, namespace, local_types) if len(node.args) == 2 else {'type': 'none'}
                    if parent.get('closed_keys') and candidates and all(repr(key) not in parent.get('items', {}) for key in candidates):
                        return fallback
                    # A missing key may return the default. Keep nested shapes
                    # only when both alternatives support the operation.
                    return merge_shapes([result, fallback]) if result else fallback if parent.get('empty') else None
                if method in ('values', 'keys', 'items', 'copy'):
                    if method == 'copy':
                        return parent
                    element = parent.get('element') if method == 'values' else parent.get('key')
                    if method == 'items':
                        element = {'type': 'container', 'container_kind': 'sequence', 'immutable': True,
                                   'length': 2, 'closed_items': True,
                                   'items': {repr(0): parent.get('key'), repr(1): parent.get('element')}}
                    return {'type': 'container', 'container_kind': 'sequence', 'element': element,
                            'empty': bool(parent.get('empty')), 'runtime_empty': bool(parent.get('runtime_empty'))}
            if isinstance(node.func.value, ast.Call) and registry.value(node.func.value.func, namespace) is builtins.globals and method == 'get' and node.args:
                key, known = constant_value(source(node.args[0]))
                if known and isinstance(key, string_types):
                    space = namespace if namespace is not None else vars(registry.renpy.store)
                    if key in space:
                        return runtime_shape(registry, space[key])
                    return data_shape(registry, node.args[1], names, namespace, local_types) if len(node.args) == 2 else {'type': 'none'}
        if candidate is builtins.enumerate and 1 <= len(node.args) <= 2 and not node.keywords:
            element = iterable_shape(data_shape(registry, node.args[0], names, namespace, local_types))
            return {'type': 'container', 'container_kind': 'sequence', 'element':
                    {'type': 'container', 'container_kind': 'sequence', 'items': {'0': {'type': 'number'}, '1': element}}}
        native_list = (type(candidate) is type and candidate.__module__ in ('renpy.revertable', 'renpy.python') and
                       candidate.__name__ == 'RevertableList')
        if (candidate is builtins.list or candidate is builtins.tuple or native_list or
                native_function(candidate, 'revertable_list', ('renpy.revertable', 'renpy.python'))) and not node.keywords and len(node.args) <= 1:
            if not node.args:
                return {'type': 'container', 'container_kind': 'sequence', 'empty': True, 'element': None}
            parent = data_shape(registry, node.args[0], names, namespace, local_types)
            if parent and parent['type'] in ('container', 'string', 'range'):
                return {'type': 'container', 'container_kind': 'sequence', 'empty': bool(parent.get('empty')),
                        'runtime_empty': bool(parent.get('runtime_empty')),
                        'element': iterable_shape(parent)}
        if native_function(candidate, 'choice', ('random', 'renpy.revertable', 'renpy.python')) and node.args:
            return iterable_shape(data_shape(registry, node.args[0], names, namespace, local_types))
        # The specialized summary records return shapes at each actual return,
        # after assignments and loop bindings have been analyzed.
        if (type(candidate) is types.FunctionType or type(candidate) is types.MethodType and issubclass(type(candidate.__self__), type)
                or shadowed and isinstance(node.func, ast.Attribute)):
            effect = registry.resolve_call(node, names, namespace=namespace, local_types=local_types)
            if effect and effect.kind == 'function_call':
                summary = registry.summaries[effect.reason.split(':', 1)[1]]
                return summary.get('return_shape')
        from .runtime_compat import plain_class
        if plain_class(candidate):
            from .engine_contracts import native_effect, native_absolute
            if native_absolute(candidate):
                return {'type': 'number'}
            native = native_effect(registry, candidate, node, names, '', namespace, local_types)
            if native and native.kind == 'presentation_constructor':
                if native.reason == 'native-adjustment-constructor':
                    import inspect
                    from .runtime_compat import static_attribute
                    defaults = inspect.getcallargs(static_attribute(candidate, '__init__'), None)
                    fields = {name: runtime_shape(registry, defaults[name]) for name in ('changed', 'raw_changed')
                              if name in defaults}
                    return {'type': registry.class_type(candidate), 'fields': fields}
                if native.reason == 'native-screen-action-constructor':
                    summary = registry.initializer_summary(candidate, node, names, namespace, local_types)
                    if summary and summary['precision'] != 'unknown':
                        return {'type': registry.class_type(candidate), 'fields': summary.get('field_shapes', {}),
                                'fields_known': True}
                return {'type': registry.class_type(candidate)}
            effect = registry.constructor_effect(candidate, node, names, '', namespace, local_types)
            if effect:
                from .runtime_compat import static_attribute
                initializer = static_attribute(candidate, '__init__', None)
                if type(initializer) is not types.FunctionType:
                    return {'type': registry.class_type(candidate)}
                summary = registry.initializer_summary(candidate, node, names, namespace, local_types)
                return {'type': registry.class_type(candidate), 'fields': summary.get('field_shapes', {}),
                        'fields_known': True}
    if not any(isinstance(item, ast.Name) and (item.id in names or item.id in local_types) for item in ast.walk(node)) and isinstance(node, (ast.Name, ast.Attribute)):
        value = registry.value(node, namespace)
        known = value is not None
        if not known and isinstance(node, ast.Name):
            # Membership in the merged store does not require copying all of
            # its bindings for every inferred screen expression.
            known = (node.id in namespace if namespace is not None else
                     node.id in registry.primary_store or node.id in vars(registry.renpy.store))
        if known:
            return runtime_shape(registry, value)
    kind = data_type(registry, node, names, namespace, local_types, infer_shape=False)
    if kind in ('optional', 'callable-set', 'statement-target'):
        # A bare tag cannot carry the nested value or target set this shape requires.
        return None
    if kind:
        result = {'type': kind}
        literal, known = constant_value(source(node))
        if known and type(literal) is bool:
            result['truth'] = literal
        return result
    return None


def data_type(registry, node, names=(), namespace=None, local_types=None, infer_shape=True):
    from .function_registry import builtins
    local_types = local_types or {}
    if isinstance(node, ast.Name) and (node.id in names or node.id in local_types):
        fact = local_types.get(node.id)
        return fact.get('type') if isinstance(fact, dict) else fact
    if infer_shape and isinstance(node, (ast.Attribute, ast.Call, ast.BoolOp, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        shape = data_shape(registry, node, names, namespace, local_types)
        return shape['type'] if shape else None
    if isinstance(node, ast.Subscript):
        base = data_type(registry, node.value, names, namespace, local_types)
        index = node.slice.value if type(node.slice).__name__ == 'Index' else node.slice
        parts = (index.lower, index.upper, index.step) if isinstance(index, ast.Slice) else (index,)
        if base == 'string' and all(part is None or data_type(registry, part, names, namespace, local_types) in SCALARS for part in parts):
            return 'string'
        if base == 'container':
            shape = data_shape(registry, node, names, namespace, local_types)
            return shape['type'] if shape else None
        return None
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add):
            shape = data_shape(registry, node, names, namespace, local_types)
            return shape['type'] if shape else None
        left = data_type(registry, node.left, names, namespace, local_types)
        right = data_type(registry, node.right, names, namespace, local_types)
        if isinstance(node.op, ast.Sub):
            if left in ('native-date', 'native-datetime', 'native-duration') and right == 'native-duration':
                return left
            if isinstance(node.op, ast.Sub) and left == right and left in ('native-date', 'native-datetime'):
                return 'native-duration'
        if left == right == 'number':
            return 'number'
        if left == 'string' and isinstance(node.op, ast.Mod):
            def native_format_value(shape):
                return bool(shape) and (shape['type'] in SCALARS or shape['type'] == 'container' and (
                    shape.get('empty') or native_format_value(shape.get('element'))))
            if native_format_value(data_shape(registry, node.right, names, namespace, local_types)):
                return 'string'
        if left in ('number', 'none') and right in ('number', 'none') and isinstance(node.op, ast.Mult):
            # None can raise, but cannot invoke a game arithmetic hook. On a
            # successful continuation these native operands yield a number.
            return 'number'
        if isinstance(node.op, (ast.Sub, ast.Div, ast.FloorDiv)) and left in SCALARS and right in SCALARS:
            # A None/string operand can raise, but a successful operation on
            # these native scalars can only yield a number, without game hooks.
            return 'number'
        if isinstance(node.op, ast.Mult) and (
                left == 'string' and right == 'number' or left == 'number' and right == 'string'):
            return 'string'
        return None
    if isinstance(node, ast.UnaryOp):
        operand = data_type(registry, node.operand, names, namespace, local_types)
        if isinstance(node.op, ast.Not):
            return 'number' if operand in SCALARS | frozenset(('container', 'range')) else None
        return 'number' if operand == 'number' else None
    if isinstance(node, ast.Compare):
        def plain_comparison(shape):
            if not shape:
                return False
            if shape['type'] in SCALARS:
                return True
            if shape['type'] != 'container':
                return False
            if shape.get('empty'):
                return True
            element = shape.get('key') if shape.get('container_kind') == 'dict' else shape.get('element')
            return plain_comparison(element) or bool(shape.get('items')) and all(plain_comparison(item) for item in shape['items'].values())
        return 'number' if all(plain_comparison(data_shape(registry, part, names, namespace, local_types))
                               for part in [node.left] + node.comparators) else None
    if isinstance(node, ast.Call):
        if any(isinstance(item, ast.Name) and (item.id in names or item.id in local_types) for item in ast.walk(node.func)):
            candidate = None
        else:
            candidate = registry.value(node.func, namespace)
        function_shape = data_shape(registry, node.func, names, namespace, local_types) if not isinstance(node.func, ast.Call) else None
        if function_shape and function_shape['type'].startswith('callable:'):
            candidate = registry.callables[function_shape['type']]
        args = [data_type(registry, item, names, namespace, local_types) for item in node.args]
        if type(candidate) is types.BuiltinFunctionType and candidate.__module__ == 'time' and candidate.__name__ in (
                'time', 'monotonic', 'perf_counter', 'clock') and not node.args and not node.keywords:
            return 'number'
        if type(candidate) is types.BuiltinFunctionType and candidate.__module__ == 'math' and all(item in SCALARS for item in args):
            return 'number'
        if not node.keywords and all(item in SCALARS for item in args):
            if any(candidate is item for item in (builtins.str, getattr(builtins, 'unicode', None))) and candidate is not None:
                return 'string'
            if any(candidate is item for item in (builtins.int, builtins.float, builtins.bool, builtins.abs, builtins.round, builtins.pow)):
                return 'number'
        if any(candidate is item for item in (builtins.range, getattr(builtins, 'xrange', None))) and candidate is not None:
            if not node.keywords and args and all(item == 'number' for item in args):
                return 'range'
        if any(candidate is item for item in (builtins.list, builtins.tuple)) and not node.keywords and all(
                item in ('container', 'string', 'range') for item in args):
            return 'container'
        if candidate is builtins.len and len(args) == 1 and args[0] in ('string', 'container', 'range'):
            return 'number'
        if (candidate is builtins.min or candidate is builtins.max) and args and all(item == 'number' for item in args):
            return 'number'
        if (candidate is builtins.min or candidate is builtins.max) and len(node.args) == 1 and not node.keywords:
            element = iterable_shape(data_shape(registry, node.args[0], names, namespace, local_types))
            if element and element['type'] == 'number':
                return 'number'
        if candidate is builtins.sum and node.args:
            element = iterable_shape(data_shape(registry, node.args[0], names, namespace, local_types))
            if element and element['type'] == 'number':
                return 'number'
        if (candidate is builtins.any or candidate is builtins.all) and len(node.args) == 1 and not node.keywords:
            shape = data_shape(registry, node.args[0], names, namespace, local_types)
            element = iterable_shape(shape)
            if shape and (shape.get('empty') or element and element['type'] in SCALARS):
                return 'number'
        if isinstance(node.func, ast.Attribute) and data_type(registry, node.func.value, names, namespace, local_types) in SCALARS:
            if node.func.attr in ('strip', 'lstrip', 'rstrip', 'upper', 'lower', 'title', 'capitalize',
                                  'casefold', 'swapcase', 'replace', 'zfill', 'ljust', 'rjust', 'center', 'format'):
                return 'string'
        from .engine_contracts import native_function
        if native_function(candidate, '_p', ('renpy.minstore',)):
            from .engine_contracts import native_effect
            effect = native_effect(registry, candidate, node, names, '', namespace, local_types)
            return 'string' if effect is not None and effect.kind == 'value' else None
        if native_function(candidate, 'image_exists', ('renpy.display.image',)):
            return 'number'
        if (native_function(candidate, 'call_stack_depth', ('renpy.exports', 'renpy.exports.contextexports'))
                and not node.args and not node.keywords):
            return 'number'
        if native_function(candidate, 'revertable_range', ('renpy.revertable', 'renpy.python')):
            if not node.keywords and args and all(item == 'number' for item in args):
                return 'range'
        if native_function(candidate, 'input', ('renpy.exports', 'renpy.exports.inputexports')) or native_function(
                candidate, 'translate_string', ('renpy.translation',)):
            return 'string'
        if native_function(candidate, 'uniform', ('renpy.revertable', 'renpy.python')) or native_function(
                candidate, 'random', ('random', 'renpy.revertable', 'renpy.python')):
            return 'number'
        if native_function(candidate, 'uniform', ('random',)):
            from .engine_contracts import native_float_random
            return 'number' if native_float_random(registry, candidate, node, names, namespace, local_types) else None
        if type(candidate) is types.FunctionType:
            identifier = registry.register(candidate)
            if identifier and identifier not in registry.active:
                operations = registry.summaries[identifier]['program']['operations']
                if operations and operations[-1]['op'] == 'return':
                    shape = registry.summaries[identifier].get('return_shape')
                    if shape:
                        return shape['type']
                    # An earlier conditional return can have a different type.
                    # Read every return from this function, excluding nested defs.
                    pending, kinds = list(operations), set()
                    while pending:
                        operation = pending.pop()
                        if operation['op'] == 'return':
                            value = operation.get('expression') or {}
                            if not value.get('constant_known'):
                                return None
                            literal = value['constant_value']
                            kinds.add('none' if literal is None else 'string' if isinstance(literal, string_types)
                                      else 'number' if type(literal) in (bool, int, float) else None)
                        for branch in ('body', 'else', 'normal', 'finally'):
                            pending.extend(operation.get(branch, ()))
                    return next(iter(kinds)) if len(kinds) == 1 else None
        return None
    if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
        return 'container'
    value, known = constant_value(source(node))
    if not known and not any(isinstance(item, ast.Name) and (item.id in names or item.id in local_types) for item in ast.walk(node)):
        value = registry.value(node, namespace)
        known = value is not None
    if known and any(type(value) is native for native in scalar_types):
        return 'none' if value is None else 'string' if isinstance(value, string_types) else 'number'
    from .function_effects import plain_container
    if known and plain_container(value):
        return 'container'
    if known:
        return registry.object_type(value)
    return None
