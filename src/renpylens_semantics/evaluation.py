"""Bounded evaluation for current text and optional native prediction.

Only copied data and statically proven pure function bodies are interpreted.
Future statement execution and route policy belong to the native guest.
"""
from .function_source import function_syntax
from .text_sources import character_properties
import re

# Bound width and precision before calling the built-in formatter.
_SCALAR_FORMAT = re.compile(r'^(?:[^{}\[\]\n]?[<>=^])?[+ -]?#?0?[0-9]{0,3}[,_]?(?:\.[0-9]{1,3})?[bcdeEfFgGnosxX%]?\Z')

def _default_format_text(renpy, source, resolve):
    if "[" not in source:
        return source
    substitutions = getattr(renpy, "substitutions", None)
    parser = getattr(substitutions, "parse", None)
    legacy = parser is None
    if legacy:
        parser = getattr(getattr(substitutions, "formatter", None), "parse", None)
    if parser is None:
        raise ValueError("substitution-parser-unavailable")
    parts = []
    for literal, code, conversion, spec in parser(source):
        if legacy:
            conversion, spec = spec, conversion
        parts.append(literal)
        if code is not None:
            parts.append(resolve(code, conversion, spec))
    return "".join(parts)

def _default_strip_text_tags(cleaned):
    import re as _tre
    def strip_tag(match):
        return "{{" if match.group(0) == "{{" else ""

    for _ in range(3):
        new_cleaned = _tre.sub(r"\{\{|\{[^{}]*\}", strip_tag, cleaned)
        if new_cleaned == cleaned:
            break
        cleaned = new_cleaned

    cleaned = _tre.sub(
        r"\{\{|\{/?(?:color|alpha|font|size|b|i|u|s|a|cps|w|p|nw|fast|k|rt|rb|space|vspace)\b[^}\n]*\}?",
        strip_tag,
        cleaned,
        flags=_tre.IGNORECASE,
    )
    return cleaned.replace("{{", "{")


class _EvaluationContext(object):
    pass


def make_evaluation(renpy, services=None, max_steps=1500, time_budget=0.05):
    import ast
    import inspect
    import operator
    import time
    import types
    try:
        import __builtin__ as builtin
    except ImportError:
        import builtins as builtin
    services = services or {}
    _translator_format_text = services.get("format_text", _default_format_text)
    _translator_strip_text_tags = services.get("strip_text_tags", _default_strip_text_tags)
    extensions = {}
    # Ren'Py replaces store.list/dict/set with revertable subclasses. Type
    # checks must also recognize ordinary objects from engine modules.
    list, tuple, dict, set = builtin.list, builtin.tuple, builtin.dict, builtin.set
    str, int, float, bool, object = builtin.str, builtin.int, builtin.float, builtin.bool, builtin.object
    len, abs, min, max, round, any, all = builtin.len, builtin.abs, builtin.min, builtin.max, builtin.round, builtin.any, builtin.all

    clock = getattr(time, "perf_counter", time.time)
    started = clock()
    slice_started = [started]
    slice_steps = [0]
    steps = [0]
    memo = {}
    shadow = {}
    missing = object()
    unknown_objects = "\x00unknown_objects"
    random_uncertain = "\x00random_uncertain"
    effect_undo = []

    class UnknownValue(object):
        def __init__(self, name):
            self.name = name

    class DeferredAppend(UnknownValue):
        pass
    string_types = (str,)
    for extra_name in ("unicode", "basestring"):
        extra = getattr(builtin, extra_name, None)
        if extra is not None and extra not in string_types:
            string_types += (extra,)
    try:
        from future.types.newstr import newstr
        from future.types.newbytes import newbytes
        string_types += (newstr, newbytes)
    except Exception:
        pass

    number_types = (int, float, bool)
    extra_long = getattr(builtin, "long", None)
    if extra_long is not None and extra_long not in number_types:
        number_types += (extra_long,)
    try:
        from future.types.newint import newint
        number_types += (newint,)
    except Exception:
        pass

    scalar_types = string_types + number_types + (type(None),)
    containers = {list: list, tuple: tuple, dict: dict, set: set}
    try:
        from future.types.newdict import newdict
        from future.types.newlist import newlist
        containers[newdict] = dict
        containers[newlist] = list
    except Exception:
        pass
    for module_name in ("revertable", "python"):
        module = getattr(renpy, module_name, None)
        for name, base in (("RevertableList", list), ("RevertableDict", dict), ("RevertableSet", set)):
            kind = getattr(module, name, None)
            if kind is not None:
                containers[kind] = base

    class Stop(Exception):
        pass

    record_values = "\x00record_fields"
    record_edits = []
    record_types = tuple(kind for kind in (
        getattr(getattr(renpy, module_name, None), "RevertableObject", None)
        for module_name in ("revertable", "python")) if kind is not None)

    class StateRecord(object):
        def __init__(self, source, fields):
            self.source = source
            self.fields = fields

        def __repr__(self):
            raise Stop("unsupported-record-use")

        __str__ = __repr__
        __bool__ = __nonzero__ = __repr__


    def unknown_identity(value):
        identity = id(value)
        return identity in shadow.get(unknown_objects, set()) or (record_edits and any(
            identity in identities for edit in record_edits for identities in edit[2].values()))


    def snapshot_record(value, kind):
        if not record_types or type(kind) is not type or not issubclass(kind, record_types):
            raise Stop("unsupported-value")
        for base in kind.__mro__:
            if base is object or base in record_types:
                continue
            if any(name in base.__dict__ for name in
                   ("__getattribute__", "__getattr__", "__setattr__", "__dict__", "__slots__")):
                raise Stop("unsupported-value")
        fields = object.__getattribute__(value, "__dict__")
        if type(fields) is not dict or len(fields) > 128:
            raise Stop("unsupported-value")
        record = StateRecord(value, dict.copy(fields))
        memo[id(value)] = record
        return record


    def scalar_sequence(value):
        return (containers.get(type(value)) in (list, tuple) and len(value) <= 128
                and all(type(item) in scalar_types for item in value))


    def record_data(record, name, formatting=False):
        if unknown_identity(record.source):
            raise Stop("function-dependency")
        if record_edits and record_edits[-1][0] is record and name in record_edits[-1][1]:
            value = record_edits[-1][1][name]
        else:
            changes = shadow.get(record_values, {}).get(id(record.source), {})
            value = changes.get(name, record.fields.get(name, missing))
        if isinstance(value, UnknownValue):
            raise Stop("function-dependency:" + name)
        if unknown_identity(value):
            raise Stop("function-dependency")
        if function_receivers and containers.get(type(value)) in (list, tuple, dict, set):
            return clone(value)
        if type(value) not in scalar_types and not (formatting and scalar_sequence(value)):
            raise Stop("unsupported-record-field")
        return value


    def record_descriptor(record, name):
        for base in type(record.source).__mro__:
            if name in base.__dict__:
                return base.__dict__[name]
        return missing


    def function_statements(syntax):
        statements = syntax.body
        if (statements and isinstance(statements[0], ast.Expr) and
                isinstance(getattr(statements[0].value, "value", getattr(statements[0].value, "s", None)), string_types)):
            return statements[1:]
        return statements


    def record_field(record, name, formatting=False):
        descriptor = record_descriptor(record, name)
        if descriptor is missing:
            return record_data(record, name, formatting)
        if (function_receivers and record is function_receivers[-1] and type(descriptor) in scalar_types
                and name not in record.fields and name not in shadow.get(record_values, {}).get(id(record.source), {})):
            return descriptor
        if type(descriptor) is not property or descriptor.fget is None:
            raise Stop("unsupported-record-field")
        syntax = function_syntax(descriptor.fget, renpy)
        if isinstance(syntax, ast.FunctionDef) and len(syntax.args.args) == 1:
            statements = function_statements(syntax)
            if len(statements) == 1 and isinstance(statements[0], ast.Return):
                field = statements[0].value
                receiver = syntax.args.args[0]
                if (isinstance(field, ast.Attribute) and isinstance(field.value, ast.Name)
                        and field.value.id == getattr(receiver, "arg", getattr(receiver, "id", ""))
                        and not field.attr.startswith("__") and record_descriptor(record, field.attr) is missing):
                    return record_data(record, field.attr, formatting)
        raise Stop("unsupported-record-getter")

    def require_known_object(value, name=None):
        changes = shadow.get(record_values, {}).get(id(value), {})
        if unknown_identity(value) or any(isinstance(item, UnknownValue) for item in changes.values()):
            raise Stop("function-dependency:" + name if name else "function-dependency")

    def tick():
        steps[0] += 1
        slice_steps[0] += 1
        if slice_steps[0] > max_steps or clock() - slice_started[0] > time_budget:
            raise Stop("work-budget")


    def clone(value):
        if isinstance(value, UnknownValue):
            return value
        if unknown_identity(value):
            raise Stop("function-dependency")
        kind = type(value)
        if kind in scalar_types or kind is StateRecord:
            return value
        if id(value) in memo:
            return memo[id(value)]
        tick()
        base = containers.get(kind)
        if base is None:
            return snapshot_record(value, kind)
        if len(value) > 4096:
            raise Stop("value-budget")
        result = {} if base is dict else [] if base in (list, tuple) else set()
        memo[id(value)] = result
        try:
            if base is dict:
                for key, item in dict.items(value):
                    tick()
                    result[clone(key)] = clone(item)
            else:
                for item in base.__iter__(value):
                    tick()
                    if base is set:
                        result.add(clone(item))
                    else:
                        result.append(clone(item))
        except Exception:
            memo.pop(id(value), None)
            raise
        if base is tuple:
            result = tuple(result)
            memo[id(value)] = result
        memo[id(result)] = result
        return result


    def read(name):
        if record_edits and any(name in edit[2] for edit in record_edits):
            raise Stop("function-dependency:" + name)
        if name not in shadow:
            if name.startswith("persistent."):
                shadow[name] = clone(renpy.store.persistent.__dict__.get(name[11:], None))
            else:
                if name not in renpy.store.__dict__:
                    raise Stop("missing-variable")
                shadow[name] = clone(renpy.store.__dict__[name])
        if shadow[name] is missing:
            raise Stop("missing-variable")
        if isinstance(shadow[name], UnknownValue):
            raise Stop("function-dependency:" + name)
        # Already-cloned containers can alias a value mutated by an opaque call.
        def check(value, seen):
            if isinstance(value, UnknownValue):
                raise Stop("function-dependency:" + name)
            if unknown_identity(value):
                raise Stop("function-dependency:" + name)
            if id(value) in seen:
                return
            seen.add(id(value))
            if containers.get(type(value)) is not None:
                tick()
                values = value.values() if isinstance(value, dict) else value
                for item in values:
                    check(item, seen)
        if shadow.get(unknown_objects) or record_edits:
            check(shadow[name], set())
        return shadow[name]


    function_locals = []
    function_stack = []
    function_receivers = []
    condition_values = []

    def builtin_binding(name, value):
        return (name not in shadow and (not function_locals or name not in function_locals[-1])
                and renpy.store.__dict__.get(name, value) is value)

    def global_name(tree, name):
        return (isinstance(tree, ast.Name) and tree.id == name
                and (not function_locals or name not in function_locals[-1]))

    def has_unpack(call):
        return (getattr(call, "starargs", None) or getattr(call, "kwargs", None)
                or any(k.arg is None for k in call.keywords)
                or any(isinstance(a, getattr(ast, "Starred", ())) for a in call.args))

    def persistent_binding():
        return (type(renpy.store.__dict__.get("persistent")) is
                getattr(getattr(renpy, "persistent", None), "Persistent", None)
                and "persistent" not in shadow and (not function_locals or "persistent" not in function_locals[-1]))

    def globals_lookup(tree):
        func = tree.func
        return (isinstance(func, ast.Attribute) and func.attr == "get" and isinstance(func.value, ast.Call)
                and isinstance(func.value.func, ast.Name) and func.value.func.id == "globals"
                and not func.value.args and not func.value.keywords and not has_unpack(func.value)
                and builtin_binding("globals", builtin.globals)
                and len(tree.args) in (1, 2) and not tree.keywords and not has_unpack(tree))

    def global_value(name, default):
        if type(name) not in string_types or "." in name or "\x00" in name:
            raise Stop("unsupported-global-lookup")
        if name in shadow:
            return default if shadow[name] is missing else read(name)
        return read(name) if name in renpy.store.__dict__ else default

    def random_call(tree):
        func = tree.func
        return (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Attribute)
                and isinstance(func.value.value, ast.Name) and func.value.value.id == "renpy"
                and func.value.attr == "random")

    binary = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
              ast.Div: operator.truediv, ast.BitAnd: operator.and_, ast.BitOr: operator.or_}
    comparisons = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
                   ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
                   ast.Is: operator.is_, ast.IsNot: operator.is_not,
                   ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}


    def operation(op, left, right):
        if isinstance(op, ast.Mult):
            sequence, count = (left, right) if isinstance(right, number_types) else (right, left)
            if isinstance(sequence, (list, tuple) + string_types) and len(sequence) * abs(count) > 4096:
                raise Stop("value-budget")
        if isinstance(op, ast.Mod) and isinstance(left, string_types):
            raise Stop("unsupported-format-operation")
        if type(op) not in binary:
            raise Stop("unsupported-operator")
        value = binary[type(op)](left, right)
        if isinstance(value, (list, tuple) + string_types) and len(value) > 4096:
            raise Stop("value-budget")
        return value


    def expression(tree, formatting=False):
        tick()
        kind = type(tree).__name__
        if kind in ("Constant", "Num", "Str", "NameConstant"):
            return clone(getattr(tree, "value", getattr(tree, "n", getattr(tree, "s", None))))
        if isinstance(tree, ast.Name):
            if function_locals and tree.id in function_locals[-1]:
                value = function_locals[-1][tree.id]
                if value is missing:
                    raise Stop("unbound-local")
                return value
            if tree.id in ("True", "False", "None"):
                return {"True": True, "False": False, "None": None}[tree.id]
            if not function_stack and extensions.get("name") is not None:
                handled, value = extensions["name"](tree)
                if handled:
                    return value
            return read(tree.id)
        if isinstance(tree, (ast.List, ast.Tuple, ast.Set)):
            values = [expression(x) for x in tree.elts]
            return tuple(values) if isinstance(tree, ast.Tuple) else set(values) if isinstance(tree, ast.Set) else values
        if isinstance(tree, ast.Dict):
            return dict((expression(k), expression(v)) for k, v in zip(tree.keys, tree.values))
        if isinstance(tree, ast.BinOp):
            return operation(tree.op, expression(tree.left), expression(tree.right))
        if isinstance(tree, ast.UnaryOp):
            ops = {ast.Not: operator.not_, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}
            return ops[type(tree.op)](expression(tree.operand))
        if isinstance(tree, ast.BoolOp):
            for part in tree.values:
                value = expression(part)
                if isinstance(tree.op, ast.And) and not value or isinstance(tree.op, ast.Or) and value:
                    return value
            return value
        if isinstance(tree, ast.Compare):
            left = expression(tree.left)
            for op, part in zip(tree.ops, tree.comparators):
                right = expression(part)
                if not comparisons[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(tree, ast.IfExp):
            return expression(tree.body if expression(tree.test) else tree.orelse)
        if kind == "JoinedStr":
            parts = []
            for item in tree.values:
                if isinstance(item, ast.FormattedValue):
                    value = expression(item.value, formatting=True)
                    if ((type(value) not in scalar_types and not scalar_sequence(value)) or
                            item.format_spec is not None or item.conversion not in (-1, 115)):
                        raise Stop("unsupported-record-format")
                    if scalar_sequence(value):
                        value = containers[type(value)](value)
                    parts.append(str(value) if item.conversion == 115 else builtin.format(value))
                else:
                    parts.append(expression(item))
            return "".join(parts)
        if isinstance(tree, ast.Subscript):
            return expression(tree.value)[expression(tree.slice)]
        if isinstance(tree, ast.Attribute) and global_name(tree.value, "persistent") and not tree.attr.startswith("_"):
            if function_stack and not persistent_binding():
                raise Stop("custom-engine-object")
            return read("persistent." + tree.attr)
        if isinstance(tree, ast.Attribute) and global_name(tree.value, "store") and not function_stack:
            return read(tree.attr)
        if (isinstance(tree, ast.Attribute) and isinstance(tree.value, ast.Name)
                and tree.value.id in ("preferences", "config")
                and not tree.attr.startswith("_")):
            root_name = tree.value.id
            if root_name in shadow or (function_locals and root_name in function_locals[-1]):
                raise Stop("custom-engine-object")
            if root_name == "preferences":
                runtime = renpy.store.__dict__.get("preferences")
                native = getattr(renpy.game, "preferences", None)
                resolved = native if runtime is native else None
            else:
                resolved = native_config_object()
            values = getattr(resolved, "__dict__", {}) if resolved is not None else {}
            if resolved is None or tree.attr not in values:
                raise Stop("custom-engine-object")
            return clone(values[tree.attr])
        if isinstance(tree, ast.Attribute) and isinstance(tree.value, ast.Name) and not tree.attr.startswith("__"):
            if not function_stack and extensions.get("attribute") is not None:
                handled, value = extensions["attribute"](tree)
                if handled:
                    return value
            try:
                base = expression(tree.value)
            except KeyError:
                raise Stop("unsupported-expression:Attribute")
            except Stop as error:
                if str(error) != "unsupported-value":
                    raise
                raise Stop("unsupported-expression:Attribute")
            if type(base) is StateRecord and (not tree.attr.startswith("_") or
                    (record_edits and record_edits[-1][0] is base) or
                    (function_receivers and function_receivers[-1] is base)):
                return record_field(base, tree.attr, formatting)
            raise Stop("unsupported-expression:Attribute")
        if isinstance(tree, ast.Call) and isinstance(tree.func, ast.Name):
            if function_locals and tree.func.id in function_locals[-1]:
                raise Stop("overridden-builtin")
            if tree.func.id == "hasattr" and len(tree.args) == 2:
                root, field = tree.args
                persistent = renpy.store.__dict__.get("persistent")
                native = getattr(getattr(renpy, "persistent", None), "Persistent", None)
                if (isinstance(root, ast.Name) and root.id == "persistent" and type(persistent) is native
                        and "persistent" not in shadow and (not function_locals or "persistent" not in function_locals[-1])
                        and "hasattr" not in shadow and renpy.store.__dict__.get("hasattr", hasattr) is hasattr
                        and not tree.keywords and not getattr(tree, "starargs", None) and not getattr(tree, "kwargs", None)):
                    name = expression(field)
                    if type(name) in string_types and name and not name.startswith("_") and name not in native.__dict__:
                        # Ren'Py Persistent returns None for undefined public fields.
                        return True
            pure = {"len": len, "abs": abs, "min": min, "max": max, "int": int,
                    "float": float, "str": str, "bool": bool, "round": round,
                    "any": any, "all": all, "sum": builtin.sum}
            function = pure.get(tree.func.id)
            if function is not None and not tree.keywords and not getattr(tree, "starargs", None) and not getattr(tree, "kwargs", None):
                if tree.func.id in shadow or (tree.func.id in renpy.store.__dict__ and renpy.store.__dict__[tree.func.id] is not function):
                    raise Stop("overridden-builtin")
                return function(*[expression(arg) for arg in tree.args])
            if tree.func.id == "clamp":
                candidate = renpy.store.__dict__.get("clamp")
                code = getattr(candidate, "__code__", getattr(candidate, "func_code", None))
                names = set(getattr(code, "co_names", ())) if code else set()
                globals_dict = getattr(candidate, "__globals__", getattr(candidate, "func_globals", {}))
                if (candidate is None or code is None
                        or int(getattr(code, "co_argcount", -1)) != 3
                        or names - set(("min", "max"))
                        or globals_dict.get("min", min) is not min
                        or globals_dict.get("max", max) is not max
                        or tree.keywords
                        or getattr(tree, "starargs", None)
                        or getattr(tree, "kwargs", None)
                        or len(tree.args) != 3):
                    raise Stop("unsupported-clamp")
                value, lower, upper = [expression(arg) for arg in tree.args]
                return max(lower, min(value, upper))
            candidate = renpy.store.__dict__.get(tree.func.id)
            if candidate is not None and tree.func.id not in shadow:
                handled, value = native_string_helper(candidate, tree)
                if handled:
                    return value
                return pure_function_call(candidate, tree)
        if isinstance(tree, ast.Call) and isinstance(tree.func, ast.Attribute):
            namespace = tree.func.value
            if (not function_stack and isinstance(namespace, ast.Name) and namespace.id == "renpy"
                    and tree.func.attr == "translate_string"):
                return native_string_translation(tree)
            if not function_stack and extensions.get("call") is not None:
                handled, value = extensions["call"](tree)
                if handled:
                    return value
            if random_call(tree):
                raise Stop("random-boundary")
            if isinstance(namespace, ast.Name) and namespace.id == "renpy" and tree.func.attr == "input":
                raise Stop("interactive-input")
            if globals_lookup(tree):
                name = expression(tree.args[0])
                default = expression(tree.args[1]) if len(tree.args) == 2 else None
                return global_value(name, default)
            methods = {"strip": (0, 1), "lstrip": (0, 1), "rstrip": (0, 1), "lower": (0, 0),
                       "upper": (0, 0), "title": (0, 0), "replace": (2, 3)}
            limits = methods.get(tree.func.attr)
            if not tree.keywords and not has_unpack(tree) and (limits or tree.func.attr in ("get", "items", "index")):
                value = expression(namespace)
                args = [expression(arg) for arg in tree.args]
                if limits and type(value) in string_types and limits[0] <= len(args) <= limits[1]:
                    if tree.func.attr == "replace" and type(args[1]) in string_types and (len(value) + 1) * len(args[1]) > 4096:
                        raise Stop("value-budget")
                    return getattr(value, tree.func.attr)(*args)
                if type(value) is dict and tree.func.attr == "get" and len(args) in (1, 2):
                    return dict.get(value, *args)
                if type(value) is dict and tree.func.attr == "items" and not args:
                    return list(dict.items(value))
                if type(value) in (list, tuple) and tree.func.attr == "index" and len(args) == 1:
                    return value.index(args[0])
        if kind == "Index":
            return expression(tree.value)
        if isinstance(tree, ast.Slice):
            return slice(*[expression(x) if x is not None else None for x in (tree.lower, tree.upper, tree.step)])
        # Never invoke even a seemingly harmless game function: its globals
        # and closures still refer to the real store.
        raise Stop("unsupported-expression:" + kind)

    def code_filename(function):
        code = getattr(function, "__code__", getattr(function, "func_code", None))
        filename = getattr(code, "co_filename", "") if code else ""
        if not filename:
            return ""
        filename = filename.replace("\\", "/")
        if filename.endswith((".pyc", ".pyo", ".rpyc")):
            filename = filename[:-1]
        return filename

    def lookup_catalog_translation(source, language):
        import re
        translation = getattr(renpy, "translation", None)
        catalog = getattr(getattr(getattr(renpy, "game", None), "script", None), "translator", None)
        strings = getattr(catalog, "strings", None)
        if strings is None:
            return source, False
        table = dict.get(strings, language)
        if table is None:
            return source, True
        translations = getattr(table, "translations", None)
        if not isinstance(translations, dict):
            return source, True
        value = dict.get(translations, source)
        if value is None and not getattr(translation, "update_translations", False):
            value = dict.get(translations, re.sub(r"\{\#.*?\}", "", source))
        return (source if value is None else clone(value)), True

    def native_string_translation(call, attribute_call=True):
        translation = getattr(renpy, "translation", None)
        native = getattr(translation, "translate_string", None)
        if attribute_call:
            module = renpy.store.__dict__.get("renpy")
            valid_target = (
                module is not None and (module is renpy or module is getattr(renpy, "exports", None))
                and "renpy" not in shadow and (not function_locals or "renpy" not in function_locals[-1])
                and getattr(module, "translate_string", None) is native
            )
        else:
            valid_target = native is not None
        if (not valid_target or getattr(native, "__module__", None) != "renpy.translation"
                or getattr(call, "starargs", None) or getattr(call, "kwargs", None)
                or len(call.args) not in (1, 2) or len(call.keywords) > 1
                or (call.keywords and (len(call.args) != 1 or call.keywords[0].arg != "language"))):
            raise Stop("unsupported-expression:Call")
        source = expression(call.args[0])
        if len(call.args) == 2:
            language = expression(call.args[1])
        elif call.keywords:
            language = expression(call.keywords[0].value)
        else:
            language = renpy.game.preferences.language
        if type(source) not in string_types or (language is not None and type(language) not in string_types):
            raise Stop("unsupported-expression:Call")
        # Read the built-in catalog without creating a language table,
        # recording a missing string, or invoking game functions.
        translated, has_catalog = lookup_catalog_translation(source, language)
        if not has_catalog:
            raise Stop("unsupported-expression:Call")
        return translated

    def native_config_object():
        runtime = renpy.store.__dict__.get("config")
        native = getattr(renpy, "config", None)
        if native is None:
            return None
        if runtime is native:
            return native
        defaultstore = getattr(renpy, "defaultstore", None)
        wrapper_type = getattr(defaultstore, "_Config", None)
        wrapper_instance = getattr(defaultstore, "config", None)
        if (wrapper_type is not None and runtime is wrapper_instance
                and type(runtime) is wrapper_type
                and getattr(wrapper_type, "__module__", "") == "renpy.defaultstore"):
            return native
        return None

    def obsolete_string_translation(value):
        if "config" in shadow or (function_locals and "config" in function_locals[-1]):
            raise Stop("custom-engine-object")
        config_native = native_config_object()
        if config_native is None:
            raise Stop("custom-engine-object")
        translations = getattr(config_native, "translations", None)
        old_names = getattr(config_native, "old_names", None)
        if not translations:
            return value
        if not isinstance(translations, dict) or containers.get(type(translations)) is not dict:
            raise Stop("custom-engine-object")
        if old_names is not None and (not isinstance(old_names, dict) or containers.get(type(old_names)) is not dict):
            raise Stop("custom-engine-object")
        if type(value) not in scalar_types:
            raise Stop("custom-engine-object")
        if dict.__contains__(translations, value):
            result = dict.get(translations, value)
            if type(result) not in string_types:
                raise Stop("custom-engine-object")
            return result
        if old_names and dict.__contains__(old_names, value):
            alias = dict.get(old_names, value)
            if type(alias) in scalar_types and dict.__contains__(translations, alias):
                result = dict.get(translations, alias)
                if type(result) not in string_types:
                    raise Stop("custom-engine-object")
                return result
        return value

    def native_string_helper(candidate, call):
        if isinstance(candidate, types.FunctionType) and getattr(candidate, "__name__", None) == "_":
            filename = code_filename(candidate)
            minstore_mod = getattr(renpy, "minstore", None)
            is_minstore = (
                filename.endswith("renpy/minstore.py")
                and candidate is getattr(minstore_mod, "_", None)
                and getattr(candidate, "__globals__", getattr(candidate, "func_globals", None)) is getattr(minstore_mod, "__dict__", None)
            )
            is_obsolete = (
                filename.endswith("renpy/common/00obsolete.rpy")
                and getattr(candidate, "__globals__", getattr(candidate, "func_globals", None)) is renpy.store.__dict__
            )
            if is_minstore or is_obsolete:
                if (has_unpack(call)
                        or not ((len(call.args) == 1 and not call.keywords)
                                or (not call.args and len(call.keywords) == 1 and call.keywords[0].arg == "s"))):
                    raise Stop("unsupported-expression:Call")
                argument = call.args[0] if call.args else call.keywords[0].value
                value = expression(argument)
                if is_minstore:
                    return True, value
                return True, obsolete_string_translation(value)
        translation = getattr(renpy, "translation", None)
        native_tr = getattr(translation, "translate_string", None)
        if candidate is native_tr and native_tr is not None and getattr(native_tr, "__module__", None) == "renpy.translation":
            return True, native_string_translation(call, attribute_call=False)
        return False, None


    def evaluate(source):
        if not isinstance(source, string_types):
            raise Stop("unsupported-expression-source")
        return expression(ast.parse(source, mode="eval").body)

    def matching_condition(entries):
        # Conditions of the same Ren'Py If node share one read-only state.
        condition_values.append({})
        try:
            for index, (condition, _) in enumerate(entries):
                if condition is None or condition is True or evaluate(condition):
                    return index
        finally:
            condition_values.pop()
        return None

    def interpret_body(statements, frame, write_field=None, statement_effect=None):
        for item in statements:
            tick()
            if isinstance(item, ast.Return):
                return True, expression(item.value) if item.value is not None else None
            if isinstance(item, ast.If):
                returned, value = interpret_body(item.body if expression(item.test) else item.orelse,
                                                 frame, write_field, statement_effect)
                if returned:
                    return True, value
            elif isinstance(item, ast.For) and not item.orelse and write_field is None:
                values = expression(item.iter)
                if type(values) not in (list, tuple) or len(values) > 128:
                    raise Stop("unsupported-function-loop")
                for entry in tuple(values):
                    tick()
                    assign_local(item.target, entry, frame)
                    returned, value = interpret_body(item.body, frame, write_field, statement_effect)
                    if returned:
                        return True, value
            elif isinstance(item, ast.Assign):
                value = expression(item.value)
                for target in item.targets:
                    assign_local(target, value, frame, write_field)
            elif isinstance(item, ast.AugAssign):
                old = expression(item.target)
                if type(old) is list:
                    raise Stop("unsupported-function-body")
                value = operation(item.op, old, expression(item.value))
                assign_local(item.target, value, frame, write_field)
            elif isinstance(item, ast.Expr):
                if statement_effect is None or not statement_effect(item.value):
                    expression(item.value)
            elif isinstance(item, ast.Global) and write_field is not None and not record_edits:
                continue
            elif isinstance(item, getattr(ast, "Try", getattr(ast, "TryExcept", ()))):
                lookup = guarded_global_lookup(item)
                if lookup is None:
                    raise Stop("unsupported-function-body")
                return True, expression(lookup)
            elif not isinstance(item, ast.Pass):
                raise Stop("unsupported-function-body")
        return False, None

    def guarded_global_lookup(item):
        if (getattr(item, "finalbody", ()) or item.orelse or len(item.body) != 1
                or len(item.handlers) != 1 or item.handlers[0].type is not None
                or len(item.handlers[0].body) != 1):
            return None
        first, fallback = item.body[0], item.handlers[0].body[0]
        if (isinstance(first, ast.Return) and isinstance(first.value, ast.Call) and globals_lookup(first.value)
                and len(first.value.args) == 2 and isinstance(fallback, ast.Return)
                and isinstance(fallback.value, ast.Name) and isinstance(first.value.args[1], ast.Name)
                and fallback.value.id == first.value.args[1].id):
            return first.value
        return None


    def assign_local(target, value, frame, write_field=None):
        if isinstance(target, ast.Name) and target.id in frame:
            frame[target.id] = value
        elif isinstance(target, (ast.List, ast.Tuple)) and type(value) in (list, tuple):
            if len(target.elts) != len(value):
                raise Stop("unpack-mismatch")
            for item, part in zip(target.elts, value):
                assign_local(item, part, frame, write_field)
        elif write_field is not None:
            write_field(target, value)
        else:
            raise Stop("unsupported-function-body")

    def interpreter_syntax(function):
        if (type(function) is not types.FunctionType
                or getattr(function, "__globals__", getattr(function, "func_globals", None)) is not renpy.store.__dict__
                or getattr(function, "__closure__", getattr(function, "func_closure", None))):
            raise Stop("unsupported-expression:Call")
        code = getattr(function, "__code__", getattr(function, "func_code", None))
        non_immediate = (inspect.CO_GENERATOR | getattr(inspect, "CO_COROUTINE", 0)
                         | getattr(inspect, "CO_ASYNC_GENERATOR", 0))
        if code.co_flags & non_immediate:
            raise Stop("unsupported-expression:Call")
        syntax = function_syntax(function, renpy)
        if not isinstance(syntax, (ast.FunctionDef, ast.Lambda)) or getattr(syntax.args, "posonlyargs", ()):
            raise Stop("unsupported-expression:Call")
        return syntax

    def interpreted_call(function, call, syntax, effect=False, receiver=None):
        if function in function_stack or len(function_stack) >= 8:
            raise Stop("recursive-function")
        if call and has_unpack(call):
            raise Stop("unsupported-expression:Call")
        args = [expression(arg) for arg in (call.args if call else ())]
        if receiver is not None:
            args.insert(0, receiver)
        kwargs = dict((k.arg, expression(k.value)) for k in (call.keywords if call else ()))
        code = getattr(function, "__code__", getattr(function, "func_code", None))
        if (not kwargs and len(args) == code.co_argcount and not syntax.args.vararg and not syntax.args.kwarg
                and not getattr(syntax.args, "kwonlyargs", ()) and not any(
                    isinstance(item, ast.Tuple) for item in syntax.args.args)):
            values = dict(zip(code.co_varnames, args))
        else:
            try:
                values = inspect.getcallargs(function, *args, **kwargs)
            except TypeError:
                raise Stop("unsupported-expression:Call")
        frame = dict.fromkeys(code.co_varnames + code.co_cellvars, missing)
        supplied = set(id(value) for value in args + list(kwargs.values()))
        frame.update((name, value if id(value) in supplied else clone(value)) for name, value in values.items())
        function_receivers.append(receiver)
        function_locals.append(frame)
        function_stack.append(function)
        try:
            if isinstance(syntax, ast.Lambda):
                return expression(syntax.body)
            statements = function_statements(syntax)
            if len(statements) == 1 and isinstance(statements[0], getattr(ast, "Try", getattr(ast, "TryExcept", ()))):
                lookup = guarded_global_lookup(statements[0])
                if lookup is not None:
                    return expression(lookup)
            return interpret_body(statements, frame, write_effect if effect else None,
                                  apply_effect if effect else None)[1]
        finally:
            function_receivers.pop()
            function_stack.pop()
            function_locals.pop()

    def pure_function_call(function, call=None):
        cache = condition_values[-1] if condition_values and type(function) is types.FunctionType and call is not None and not (
            call.args or call.keywords or has_unpack(call)) else None
        if cache is not None and function in cache:
            return cache[function]
        try:
            value = interpreted_call(function, call, interpreter_syntax(function))
        except Stop as error:
            if call is not None and str(error).startswith("unsupported-function"):
                raise Stop("unsupported-expression:Call")
            raise
        if cache is not None and type(value) in scalar_types:
            cache[function] = value
        return value

    def change_item(container, key, value):
        if type(container) is dict and safe_mapping_key(key):
            present = key in container
            previous = container.get(key)
            undo = lambda: container.__setitem__(key, previous) if present else container.pop(key)
        elif type(container) is list and type(key) is int:
            previous = container[key]
            undo = lambda: container.__setitem__(key, previous)
        else:
            raise Stop("unsupported-function-assignment")
        effect_undo.append(undo)
        preserve_mutation(container)
        container[key] = value

    def safe_mapping_key(key):
        return type(key) in scalar_types or (type(key) is tuple and all(safe_mapping_key(part) for part in key))

    def preserve_mutation(collection):
        # A field can be read and changed before its other aliases are loaded.
        # Keep the changed copy reachable from the branch state.
        roots = shadow.get("\x00mutated_containers", ())
        if not any(item is collection for item in roots):
            shadow["\x00mutated_containers"] = roots + (collection,)

    def persistent_field(target):
        return (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                and target.value.id == "persistent" and not target.attr.startswith("_")
                and persistent_binding())

    def native_print():
        ordinary = getattr(builtin, "print", None)
        if ordinary is not None and builtin_binding("print", ordinary):
            return True
        minstore = getattr(renpy, "minstore", None)
        printer = getattr(minstore, "print", None)
        code = getattr(printer, "__code__", None)
        return (code is not None and printer.__globals__ is minstore.__dict__
                and code.co_filename.replace("\\", "/").endswith("renpy/minstore.py")
                and printer.__globals__.get("_print") is ordinary
                and renpy.store.__dict__.get("print") is printer and builtin_binding("print", printer))

    def write_effect(target, value):
        bound = function_receivers[-1] is not None
        if isinstance(target, ast.Name):
            if not bound:
                raise Stop("unsupported-function-assignment")
            shadow[target.id] = value
        elif isinstance(target, ast.Attribute):
            if persistent_field(target):
                shadow["persistent." + target.attr] = value
            elif bound:
                assign_record(target, value)
            else:
                raise Stop("unsupported-function-assignment")
        elif isinstance(target, ast.Subscript):
            if not bound and not persistent_field(target.value):
                raise Stop("unsupported-function-assignment")
            container = expression(target.value)
            key = expression(target.slice)
            change_item(container, key, value)
        else:
            raise Stop("unsupported-function-assignment")

    def apply_effect(tree):
        if not isinstance(tree, ast.Call) or has_unpack(tree):
            return False
        func = tree.func
        receiver = None
        if isinstance(func, ast.Name):
            if func.id == "print" and not tree.keywords and native_print():
                # Ren'Py's wrapper also schedules a rollback checkpoint.
                if any(type(expression(arg)) not in scalar_types for arg in tree.args):
                    raise Stop("unsupported-log-argument")
                return True
            if func.id in shadow or (function_locals and func.id in function_locals[-1]):
                return False
            function = renpy.store.__dict__.get(func.id)
        elif isinstance(func, ast.Attribute):
            if random_call(tree):
                raise Stop("random-boundary")
            if ((not function_locals or "renpy" not in function_locals[-1])
                    and extensions.get("statement") is not None and extensions["statement"](tree)):
                return True
            if isinstance(func.value, ast.Name) and func.value.id == "renpy":
                return False
            receiver = expression(func.value)
            if (type(receiver) in (list, dict) and not tree.keywords
                    and (not function_stack or (function_receivers and function_receivers[-1] is not None)
                         or persistent_field(func.value))):
                if type(receiver) is list and func.attr == "append" and len(tree.args) == 1:
                    if len(receiver) >= 4096:
                        raise Stop("value-budget")
                    entry = expression(tree.args[0])
                    effect_undo.append(receiver.pop)
                    preserve_mutation(receiver)
                    receiver.append(entry)
                    return True
                if func.attr == "clear" and not tree.args and hasattr(type(receiver), "clear"):
                    old = receiver.copy() if type(receiver) is dict else receiver[:]
                    restore = receiver.update if type(receiver) is dict else receiver.extend
                    effect_undo.append(lambda: restore(old))
                    preserve_mutation(receiver)
                    receiver.clear()
                    return True
                if type(receiver) is dict and func.attr == "update" and len(tree.args) == 1:
                    other = expression(tree.args[0])
                    if type(other) is not dict or len(receiver) + len(other) > 4096:
                        raise Stop("unsupported-function-assignment")
                    for key, value in other.items():
                        tick()
                        change_item(receiver, key, value)
                    return True
            if (type(receiver) is not StateRecord or func.attr.startswith("__")
                    or func.attr in receiver.fields or func.attr in shadow.get(record_values, {}).get(id(receiver.source), {})):
                return False
            function = record_descriptor(receiver, func.attr)
        else:
            return False
        if type(function) is not types.FunctionType:
            return False
        syntax = interpreter_syntax(function)
        if receiver is not None:
            try:
                check_method_random(type(receiver.source), function, syntax, set())
            except Stop as error:
                if str(error) != "random-boundary" or not prove_random_audio(receiver, function, tree):
                    raise
                return True
        interpreted_call(function, tree, syntax, effect=True, receiver=receiver)
        return True

    def prove_random_audio(receiver, function, call):
        from .audio_effects import AudioEffects, UnprovenAudio
        native_audio = extensions.get("audio_signature")
        if native_audio is None or function_stack:
            return False

        def scope(name):
            if name in shadow:
                return read(name)
            if name in renpy.store.__dict__:
                return renpy.store.__dict__[name]
            return function.__builtins__[name] if hasattr(function, "__builtins__") else builtin.__dict__[name]

        def argument(tree):
            if isinstance(tree, ast.Name) and tree.id not in shadow:
                return (scope(tree.id),)
            value = expression(tree)
            return (value.source if type(value) is StateRecord else value,)

        fields = receiver.fields.copy()
        fields.update(shadow.get(record_values, {}).get(id(receiver.source), {}))
        proof = AudioEffects(renpy, scope, receiver.source, dict((k, (v,)) for k, v in fields.items()),
                             containers, scalar_types, native_audio, tick)
        try:
            proof.function(function, [(receiver.source,)] + [argument(arg) for arg in call.args],
                           dict((item.arg, argument(item.value)) for item in call.keywords))
            if not proof.audio or not proof.random:
                return False
        except (UnprovenAudio, KeyError, TypeError, ValueError, AttributeError, IndexError):
            return False
        except Stop as error:
            if str(error) == "work-budget":
                raise
            return False
        changes = shadow.get(record_values, {}).copy()
        writes = changes.get(id(receiver.source), {}).copy()
        writes.update((name, UnknownValue(name)) for name in proof.writes)
        changes[id(receiver.source)] = writes
        shadow[record_values] = changes
        ids = shadow.get(unknown_objects, set()).union(proof.mutated)
        ids.update(id(memo[i]) for i in proof.mutated if i in memo)
        if ids:
            shadow[unknown_objects] = ids
        shadow[random_uncertain] = True
        return True

    def check_method_random(kind, function, syntax, seen):
        """Recognize RNG calls through statically resolved receiver methods."""
        if function in seen or not isinstance(syntax, ast.FunctionDef) or not syntax.args.args:
            return
        if len(seen) >= 16:
            return
        seen.add(function)
        formal = syntax.args.args[0]
        name = getattr(formal, "arg", getattr(formal, "id", ""))
        for index, part in enumerate(ast.walk(syntax)):
            if index % 16 == 0:
                tick()
            if not isinstance(part, ast.Call):
                continue
            if random_call(part):
                raise Stop("random-boundary")
            func = part.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == name:
                target = next((base.__dict__[func.attr] for base in kind.__mro__ if func.attr in base.__dict__), None)
                if type(target) is types.FunctionType:
                    check_method_random(kind, target, function_syntax(target, renpy), seen)

    def model_effect(tree):
        # Data writes are transactional. If an operation escapes the supported
        # subset, the older effect summary sees the original prediction state.
        before = shadow.copy()
        committed = False
        try:
            committed = apply_effect(tree)
        except (KeyError, TypeError, ValueError, IndexError, ArithmeticError, Stop) as error:
            if isinstance(error, Stop) and str(error) in ("random-boundary", "work-budget", "interactive-input"):
                raise
        finally:
            if not committed:
                for undo in reversed(effect_undo):
                    undo()
                shadow.clear()
                shadow.update(before)
            effect_undo[:] = []
        return committed

    def missing_name_default(statement):
        if (getattr(statement, "finalbody", ()) or statement.orelse or len(statement.body) != 1
                or len(statement.handlers) != 1 or len(statement.handlers[0].body) != 1
                or statement.handlers[0].name or not isinstance(statement.handlers[0].type, ast.Name)
                or statement.handlers[0].type.id != "NameError" or not builtin_binding("NameError", builtin.NameError)):
            return False
        lookup, fallback = statement.body[0], statement.handlers[0].body[0]
        if isinstance(lookup, ast.Expr):
            target = None
        elif isinstance(lookup, ast.Assign) and len(lookup.targets) == 1 and isinstance(lookup.targets[0], ast.Name):
            target = lookup.targets[0].id
        else:
            return False
        if (not isinstance(lookup.value, ast.Name)
                or not isinstance(fallback, ast.Assign) or len(fallback.targets) != 1
                or not isinstance(fallback.targets[0], ast.Name) or fallback.targets[0].id != lookup.value.id):
            return False
        name = lookup.value.id
        if shadow.get(name, missing) is missing and (name in shadow or name not in renpy.store.__dict__):
            if name in builtin.__dict__:
                return False
            shadow[name] = expression(fallback.value)
        elif isinstance(shadow.get(name), UnknownValue):
            raise Stop("function-dependency:" + name)
        elif target is not None:
            shadow[target] = read(name)
        return True

    def assign_record(target, value):
        if not isinstance(target.value, ast.Name) or target.attr.startswith("__"):
            raise Stop("unsupported-assignment")
        try:
            record = expression(target.value)
        except (KeyError, Stop) as error:
            if isinstance(error, Stop) and str(error) != "unsupported-value":
                raise
            raise Stop("unsupported-assignment")
        if type(record) is not StateRecord or unknown_identity(record.source):
            raise Stop("unsupported-assignment")
        if target.attr.startswith("_") and (not function_receivers or function_receivers[-1] is not record):
            raise Stop("unsupported-assignment")
        descriptor = record_descriptor(record, target.attr)
        changes = {}
        if descriptor is missing:
            if type(value) not in scalar_types and not scalar_sequence(value):
                raise Stop("unsupported-assignment")
            if not function_receivers:
                record_data(record, target.attr, formatting=True)
            changes[target.attr] = value
        elif type(descriptor) is property and descriptor.fset is not None and type(value) in scalar_types:
            interpret_setter(record, descriptor.fset, value, changes)
        else:
            raise Stop("unsupported-assignment")
        fields = shadow.setdefault(record_values, {})
        if function_receivers:
            fields = fields.copy()
            fields[id(record.source)] = fields.get(id(record.source), {}).copy()
            shadow[record_values] = fields
        fields.setdefault(id(record.source), {}).update(changes)


    def interpret_setter(record, function, value, changes):
        if (type(function) is not types.FunctionType or function in function_stack or len(function_stack) >= 8
                or getattr(function, "__globals__", getattr(function, "func_globals", None)) is not renpy.store.__dict__
                or getattr(function, "__closure__", getattr(function, "func_closure", None))):
            raise Stop("unsupported-record-setter")
        syntax = function_syntax(function, renpy)
        if not isinstance(syntax, ast.FunctionDef) or len(syntax.args.args) != 2 or syntax.args.vararg or syntax.args.kwarg:
            raise Stop("unsupported-record-setter")
        code = getattr(function, "__code__", getattr(function, "func_code", None))
        frame = dict.fromkeys(code.co_varnames + code.co_cellvars, missing)
        frame.update(inspect.getcallargs(function, record, value))
        notifications = {}

        def write_field(target, assigned):
            if (not isinstance(target, ast.Attribute) or not isinstance(target.value, ast.Name)
                    or frame.get(target.value.id) is not record or target.attr.startswith("__")
                    or record_descriptor(record, target.attr) is not missing or type(assigned) not in scalar_types):
                raise Stop("unsupported-record-setter")
            record_data(record, target.attr)
            changes[target.attr] = assigned

        def statement_effect(tree):
            if (not isinstance(tree, ast.Call) or not isinstance(tree.func, ast.Attribute)
                    or not isinstance(tree.func.value, ast.Name) or tree.keywords
                    or getattr(tree, "starargs", None) or getattr(tree, "kwargs", None)):
                return False
            name = tree.func.value.id
            if tree.func.attr == "append" and len(tree.args) == 1 and name not in frame:
                entry = expression(tree.args[0])
                original = renpy.store.__dict__.get(name, missing)
                collection = shadow.get(name, original)
                if (type(entry) not in scalar_types or
                        (type(collection) is not DeferredAppend and containers.get(type(collection)) is not list)):
                    raise Stop("unsupported-record-setter")
                # The setter's scalar result is known. Its notification list
                # and aliases are unavailable to any later decision.
                if type(collection) is not DeferredAppend:
                    notifications[name] = {id(collection)}
                    if original is not missing:
                        notifications[name].update((id(original), id(memo.get(id(original), original))))
                return True
            if name == "renpy" and tree.func.attr == "restart_interaction" and not tree.args:
                module = renpy.store.__dict__.get(name)
                native = getattr(getattr(renpy, "exports", None), "restart_interaction", None)
                code = getattr(native, "__code__", getattr(native, "func_code", None))
                filename = getattr(code, "co_filename", "").replace("\\", "/")
                return ((module is renpy or module is getattr(renpy, "exports", None)) and name not in shadow and name not in frame
                        and getattr(module, "restart_interaction", None) is native
                        and filename.endswith(("renpy/exports.py", "renpy/exports/displayexports.py")))
            return False

        function_locals.append(frame)
        function_stack.append(function)
        record_edits.append((record, changes, notifications))
        try:
            interpret_body(function_statements(syntax), frame, write_field, statement_effect)
        finally:
            record_edits.pop()
            function_stack.pop()
            function_locals.pop()
        for name, identities in notifications.items():
            shadow[unknown_objects] = shadow.get(unknown_objects, set()).union(identities)
            shadow[name] = DeferredAppend(name)


    character_substitutions = set()

    def character_name(properties):
        value = properties.get("name")
        if properties.get("dynamic", False):
            value = pure_function_call(value) if callable(value) else evaluate(value)
        if value is not None and not isinstance(value, string_types):
            raise Stop("unsupported-character-name")
        return value

    def substitution_value(code):
        tree = ast.parse(code, mode="eval").body
        name = tree.id if isinstance(tree, ast.Name) else None
        if (isinstance(tree, ast.Attribute) and isinstance(tree.value, ast.Name)
                and tree.value.id == "store"):
            name = tree.attr
        character = renpy.store.__dict__.get(name) if name not in shadow else None
        properties = character_properties(renpy, character)
        if properties is None:
            return expression(tree)
        tick()
        require_known_object(character, name)
        if id(character) in character_substitutions:
            raise Stop("recursive-character-substitution")
        # ADVCharacter.__str__ resolves its name in the live store. Reproduce
        # that text operation in shadow data instead of invoking game objects.
        character_substitutions.add(id(character))
        try:
            value = character_name(properties)
            if value is None:
                raise Stop("unsupported-character-name")
            return text_value(value, strip=False, preserve_styles=True)
        finally:
            character_substitutions.remove(id(character))

    def text_value(source, strip=True, translate=False, preserve_styles=False):
        def translate_readonly(text):
            translation = getattr(renpy, "translation", None)
            native = getattr(translation, "translate_string", None)
            if native is None:
                return text
            game = getattr(renpy, "game", None)
            preferences = getattr(game, "preferences", None)
            language = getattr(preferences, "language", None)
            if getattr(native, "__module__", None) == "renpy.translation":
                translated, has_catalog = lookup_catalog_translation(text, language)
                if has_catalog:
                    return translated
                return native(text)
            if getattr(getattr(game, "script", None), "translator", None) is not None:
                return text
            return native(text)

        if translate:
            source = translate_readonly(source)

        def resolve(code, conversion, spec):
            flags = conversion or ""
            if any(flag not in "tsqulc" for flag in flags):
                raise Stop("unsupported-substitution-format")
            value = substitution_value(code)
            if spec and (type(value) not in scalar_types or not _SCALAR_FORMAT.match(spec)):
                raise Stop("unsupported-substitution-format")
            if (flags or not spec) and type(value) not in string_types:
                value = str(value)
            if "t" in flags:
                value = translate_readonly(value)
            if "q" in flags:
                value = value.replace("{", "{{")
            if "u" in flags:
                value = value.upper()
            if "l" in flags:
                value = value.lower()
            if "c" in flags:
                value = value[:1].capitalize() + value[1:]
            if spec:
                try:
                    return builtin.format(value, spec)
                except (TypeError, ValueError, OverflowError):
                    raise Stop("unsupported-substitution-format")
            return value
        # Share syntax handling, while evaluating only in the shadow store.
        try:
            source = _translator_format_text(renpy, source, resolve)
        except ValueError as error:
            raise Stop(str(error))
        except (SyntaxError, TypeError, LookupError, ArithmeticError):
            raise Stop("unsupported-substitution-expression")
        if not preserve_styles:
            source = _translator_strip_text_tags(source)
        return source.strip() if strip else source

    def simple_display_fields(source):
        """A failed display-only field must not hide a call, getter or recursive substitution."""
        def check(code, conversion, spec):
            tree = ast.parse(code.strip(), mode='eval').body
            if (not isinstance(tree, ast.Name) or any(c not in 'stqulc' for c in conversion or '')
                    or any(c in (spec or '') for c in '{}[]')):
                raise Stop('dynamic-display-field')
            value = shadow.get(tree.id, renpy.store.__dict__.get(tree.id))
            if type(value) not in scalar_types:
                raise Stop('dynamic-display-field')
            return ''
        try:
            _translator_format_text(renpy, source, check)
            return True
        except (Stop, ValueError, SyntaxError):
            return False


    context = _EvaluationContext()
    context.tick = tick
    context.clone = clone
    context.read = read
    context.operation = operation
    context.expression = expression
    context.assign_record = assign_record
    context.model_effect = model_effect
    context.missing_name_default = missing_name_default
    context.random_uncertain = lambda: bool(shadow.get(random_uncertain))
    context.require_known_object = require_known_object
    context.matching_condition = matching_condition
    context.evaluate = evaluate
    context.pure_function_call = pure_function_call
    context.character_name = character_name
    context.text_value = text_value
    context.simple_display_fields = simple_display_fields
    context.substitution_value = substitution_value
    context.memo = memo
    context.shadow = shadow
    context.missing = missing
    context.unknown_objects = unknown_objects
    context.string_types = string_types
    context.scalar_types = scalar_types
    context.containers = containers
    context.UnknownValue = UnknownValue
    context.Stop = Stop
    context.clock = clock
    context.started = started
    context.slice_started = slice_started
    context.slice_steps = slice_steps
    context.steps = steps
    context.extensions = extensions
    return context
