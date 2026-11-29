"""Prove that a bound helper uses randomness only for audio and private state."""
import ast
import inspect
import random
import types

from .function_source import function_syntax

try:
    import __builtin__ as builtin
except ImportError:
    import builtins as builtin


class UnprovenAudio(Exception):
    pass


class Sequence(object):
    def __init__(self, elements, fixed=True):
        self.elements = elements
        self.fixed = fixed


class Record(object):
    def __init__(self, kind):
        self.kind = kind
        self.fields = {}


_SCALAR = object()
_MISSING = object()
_UNBOUND = object()


def variants(*groups):
    result = {}
    for group in groups:
        for value in group:
            result[id(value)] = value
    if len(result) > 4096:
        raise UnprovenAudio()
    return tuple(result.values())


def descriptor(kind, name):
    return next((base.__dict__[name] for base in kind.__mro__ if name in base.__dict__), _MISSING)


class AudioEffects(object):
    """Inspect both arms of conditions and the data flowing through loops.

    This visits syntax, never invokes the game or samples its RNG. The result
    describes receiver fields and aliased containers to invalidate after the
    call. Subsequent reads must be justified by the normal shadow evaluator.
    """

    def __init__(self, renpy, store, root, fields, containers, scalars, native_audio, tick):
        self.renpy = renpy
        self.store = renpy.store.__dict__
        self.read_store = store
        self.root = root
        self.root_fields = fields.copy()
        self.containers = containers
        self.scalars = scalars
        self.native_audio = native_audio
        self.tick = tick
        self.writes = set()
        self.mutated = set()
        self.stack = []
        self.audio = False
        self.random = False
        self.loop_depth = 0

    def scalar(self, values):
        if not all(value is _SCALAR or type(value) in self.scalars for value in values):
            raise UnprovenAudio()
        return values

    def elements(self, value):
        if type(value) is Sequence:
            return variants(*value.elements)
        base = self.containers.get(type(value))
        if base not in (builtin.list, builtin.tuple, builtin.set, builtin.dict) or len(value) > 4096:
            raise UnprovenAudio()
        return tuple(base.__iter__(value))

    def member(self, value, name):
        if name.startswith("__"):
            raise UnprovenAudio()
        if type(value) is Record:
            return value.fields[name]
        if type(value) is type:
            item = descriptor(value, name)
            return self.scalar((item,))
        kind = type(value)
        fields = self.object_fields(value)
        member = descriptor(kind, name)
        if member is not _MISSING and hasattr(type(member), "__get__"):
            return self.scalar((member,))
        if value is self.root and name in self.root_fields:
            return self.root_fields[name]
        return (fields.get(name, member),)

    def object_fields(self, value):
        kind = type(value)
        if (descriptor(kind, "__getattribute__") is not object.__getattribute__
                or descriptor(kind, "__getattr__") is not _MISSING
                or type(descriptor(kind, "__dict__")) not in (types.GetSetDescriptorType, types.MemberDescriptorType)):
            raise UnprovenAudio()
        return object.__getattribute__(value, "__dict__")

    def method(self, value, name):
        if name.startswith("__") or descriptor(type(value), "__getattribute__") is not object.__getattribute__:
            raise UnprovenAudio()
        if name in self.object_fields(value) or name in self.root_fields:
            raise UnprovenAudio()
        return descriptor(type(value), name)

    def safe_format(self, template, args, keywords):
        from string import Formatter
        self.scalar(variants(*(args + list(keywords.values()))))
        for text, field, spec, conversion in Formatter().parse(template):
            if field is not None and (("." in field or "[" in field) or "{" in spec):
                raise UnprovenAudio()
        return (_SCALAR,)

    def engine_range(self, target):
        module = getattr(self.renpy, "revertable", None)
        native = getattr(module, "revertable_range", None)
        code = getattr(native, "__code__", None)
        return (target is native and code is not None and native.__globals__ is module.__dict__
                and code.co_filename.replace("\\", "/").endswith("renpy/revertable.py"))

    def can_construct(self, target):
        if (type(target) is not type or descriptor(target, "__getattribute__") is not object.__getattribute__
                or descriptor(target, "__getattr__") is not _MISSING or descriptor(target, "__del__") is not _MISSING):
            return False
        native = getattr(getattr(self.renpy, "revertable", None), "RevertableObject", None)
        return any(all(descriptor(target, name) is descriptor(base, name) for name in ("__new__", "__setattr__"))
                   for base in (object, native) if base is not None)

    def native_rng(self, runtime):
        rng = vars(runtime).get("random")
        module = getattr(self.renpy, "revertable", None)
        expected = getattr(module, "DetRandom", None)
        methods = ("random", "getrandbits", "_randbelow", "randrange", "randint", "choice", "uniform")
        if (rng is None or rng is not getattr(getattr(self.renpy, "rollback", None), "rng", None)
                or type(rng) is not expected or any(name in vars(rng) for name in methods)):
            raise UnprovenAudio()
        for name in methods:
            method = descriptor(expected, name)
            code = getattr(method, "__code__", None)
            if code is None:
                if type(method) is not types.MethodDescriptorType or method.__objclass__.__module__ != "_random":
                    raise UnprovenAudio()
                continue
            source = code.co_filename.replace("\\", "/")
            if name == "random":
                if not source.endswith("renpy/revertable.py") or method.__globals__ is not module.__dict__:
                    raise UnprovenAudio()
            elif source.rsplit("/", 1)[-1] != "random.py" or method.__globals__ is not random.__dict__:
                raise UnprovenAudio()

    def lookup(self, values, keys, fallback=()):
        self.scalar(keys)
        result = []
        for value in values:
            self.tick()
            base = self.containers.get(type(value))
            if base is builtin.dict:
                if len(value) > 4096 or not all(type(key) in self.scalars for key in builtin.dict.keys(value)):
                    raise UnprovenAudio()
                if id(value) in self.mutated:
                    result.append(_SCALAR)
                    result.extend(fallback)
                    continue
                for key in keys:
                    if key is _SCALAR:
                        result.extend(builtin.dict.values(value))
                        result.extend(fallback)
                    else:
                        result.extend((builtin.dict.__getitem__(value, key),) if key in value else fallback)
            elif type(value) is Sequence or base in (builtin.list, builtin.tuple):
                result.extend(self.elements(value))
            else:
                self.scalar((value,))
                result.append(_SCALAR)
        return variants(result)

    def value(self, node, frame):
        self.tick()
        if node is None:
            return (None,)
        if isinstance(node, ast.Name):
            if node.id in frame:
                result = frame[node.id]
                if not result or any(value is _UNBOUND for value in result):
                    raise UnprovenAudio()
                return result
            return (self.read_store(node.id),)
        if type(node).__name__ in ("Constant", "Num", "Str", "NameConstant"):
            return self.scalar((ast.literal_eval(node),))
        if isinstance(node, ast.Attribute):
            return variants(*(self.member(value, node.attr) for value in self.value(node.value, frame)))
        if isinstance(node, (ast.List, ast.Tuple)):
            return (Sequence([self.value(item, frame) for item in node.elts]),)
        if isinstance(node, ast.Dict) and not node.keys:
            return ({},)
        if isinstance(node, ast.Subscript):
            return self.lookup(self.value(node.value, frame), self.value(node.slice, frame))
        if type(node).__name__ == "Index":
            return self.value(node.value, frame)
        if isinstance(node, (ast.ListComp, ast.GeneratorExp)) and len(node.generators) == 1:
            generator = node.generators[0]
            if generator.ifs or getattr(generator, "is_async", False):
                raise UnprovenAudio()
            nested = frame.copy()
            entries = variants(*(self.elements(item) for item in self.value(generator.iter, frame)))
            self.bind(generator.target, entries, nested)
            return (Sequence([self.value(node.elt, nested)], fixed=False),)
        if isinstance(node, ast.IfExp):
            truth = self.condition(node.test, frame)
            if truth is not None:
                return self.value(node.body if truth else node.orelse, frame)
            return variants(self.value(node.body, frame), self.value(node.orelse, frame))
        if isinstance(node, ast.BoolOp):
            values = variants(*(self.value(child, frame) for child in node.values))
            self.scalar(tuple(value for value in values if not self.is_collection(value)))
            return values
        if isinstance(node, (ast.BinOp, ast.UnaryOp, ast.Compare)):
            for child in ast.iter_child_nodes(node):
                if not isinstance(child, ast.expr):
                    continue
                for value in self.value(child, frame):
                    if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops) and (
                            type(value) is Sequence or self.containers.get(type(value)) is not None):
                        self.scalar(self.elements(value))
                    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and self.is_collection(value):
                        continue
                    else:
                        self.scalar((value,))
            return (_SCALAR,)
        if isinstance(node, ast.Call):
            return self.call(node, frame)
        raise UnprovenAudio()

    def is_collection(self, value):
        return type(value) is Sequence or self.containers.get(type(value)) is not None

    def call(self, node, frame):
        if (getattr(node, "starargs", None) or getattr(node, "kwargs", None)
                or any(k.arg is None for k in node.keywords)):
            raise UnprovenAudio()
        args = [self.value(arg, frame) for arg in node.args]
        keywords = dict((arg.arg, self.value(arg.value, frame)) for arg in node.keywords)
        func = node.func
        if isinstance(func, ast.Name):
            target, = self.value(func, frame)
            is_range = target is builtin.range or self.engine_range(target)
            if is_range or any(target is value for value in (builtin.len, builtin.sum, builtin.max, builtin.min,
                                                  builtin.RuntimeError, builtin.ValueError)):
                for collection in variants(*(args + list(keywords.values()))):
                    if type(collection) is Sequence or self.containers.get(type(collection)) is not None:
                        self.scalar(self.elements(collection))
                    else:
                        self.scalar((collection,))
                return (Sequence([(_SCALAR,)], fixed=False),) if is_range else (_SCALAR,)
            if self.can_construct(target):
                instance = Record(target)
                self.function(descriptor(target, "__init__"), [(instance,)] + args, keywords)
                return (instance,)
            if type(target) is types.FunctionType:
                return self.function(target, args, keywords)
        if not isinstance(func, ast.Attribute):
            raise UnprovenAudio()
        namespace = func.value
        if isinstance(namespace, ast.Attribute) and isinstance(namespace.value, ast.Name) and (
                namespace.value.id == "renpy" and "renpy" not in frame):
            runtime = self.read_store("renpy")
            if (runtime is not self.store.get("renpy")
                    or (runtime is not self.renpy and runtime is not getattr(self.renpy, "exports", None))):
                raise UnprovenAudio()
            if namespace.attr == "random":
                if not self.random:
                    self.native_rng(runtime)
                arity = {"random": 0, "uniform": 2, "randint": 2, "choice": 1}.get(func.attr)
                if arity is None or len(args) != arity or keywords:
                    raise UnprovenAudio()
                self.random = True
                if func.attr == "choice":
                    return self.scalar(variants(*(self.elements(item) for item in args[0])))
                self.scalar(variants(*args))
                return (_SCALAR,)
            if self.native_audio(node):
                for value in variants(*(args + list(keywords.values()))):
                    if type(value) is Sequence or self.containers.get(type(value)) in (builtin.list, builtin.tuple):
                        self.scalar(self.elements(value))
                    else:
                        self.scalar((value,))
                self.audio = True
                return (None,)
        receivers = self.value(namespace, frame)
        result = []
        for receiver in receivers:
            if receiver is self.root:
                result.extend(self.function(self.method(receiver, func.attr), [(receiver,)] + args, keywords))
            elif func.attr == "append" and type(receiver) is Sequence and len(args) == 1 and not keywords:
                receiver.fixed = False
                receiver.elements.append(args[0])
                result.append(None)
            elif (func.attr == "get" and self.containers.get(type(receiver)) is builtin.dict
                  and 1 <= len(args) <= 2 and not keywords):
                result.extend(self.lookup((receiver,), args[0], args[1] if len(args) == 2 else (None,)))
            elif func.attr == "format" and type(receiver) in self.scalars and isinstance(receiver, getattr(builtin, "basestring", str)):
                result.extend(self.safe_format(receiver, args, keywords))
            else:
                raise UnprovenAudio()
        return variants(result)

    def bind(self, target, values, frame):
        if isinstance(target, ast.Name):
            frame[target.id] = values
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            for index, child in enumerate(target.elts):
                groups = []
                for value in values:
                    if type(value) is Sequence and len(value.elements) == len(target.elts):
                        groups.append(value.elements[index])
                    elif self.containers.get(type(value)) in (builtin.tuple, builtin.list) and len(value) == len(target.elts):
                        groups.append((value[index],))
                    else:
                        raise UnprovenAudio()
                self.bind(child, variants(*groups), frame)
            return
        if isinstance(target, ast.Attribute) and not target.attr.startswith("__"):
            owner, = self.value(target.value, frame)
            if type(owner) is Record:
                existing = descriptor(owner.kind, target.attr)
                if existing is not _MISSING and hasattr(type(existing), "__set__"):
                    raise UnprovenAudio()
                owner.fields[target.attr] = variants(owner.fields.get(target.attr, ()), values)
                return
            if owner is self.root:
                if self.loop_depth:
                    raise UnprovenAudio()
                existing = descriptor(type(owner), target.attr)
                if existing is not _MISSING and hasattr(type(existing), "__set__"):
                    raise UnprovenAudio()
                self.root_fields[target.attr] = values
                self.writes.add(target.attr)
                return
        if (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Attribute)
                and all(v is self.root for v in self.value(target.value.value, frame))):
            self.scalar(self.value(target.slice, frame))
            self.scalar(values)
            for collection in self.value(target.value, frame):
                if self.containers.get(type(collection)) is not builtin.dict:
                    raise UnprovenAudio()
                self.scalar(builtin.dict.keys(collection))
                self.scalar(builtin.dict.values(collection))
                self.mutated.add(id(collection))
            return
        raise UnprovenAudio()

    def body(self, statements, frame, returned):
        for item in statements:
            self.tick()
            if isinstance(item, ast.Assign):
                value = self.value(item.value, frame)
                for target in item.targets:
                    self.bind(target, value, frame)
            elif isinstance(item, ast.AugAssign) and isinstance(item.target, ast.Name):
                self.scalar(variants(self.value(item.target, frame), self.value(item.value, frame)))
                self.bind(item.target, (_SCALAR,), frame)
            elif isinstance(item, ast.Expr):
                self.value(item.value, frame)
            elif isinstance(item, ast.Return):
                returned.extend(self.value(item.value, frame))
            elif isinstance(item, ast.If):
                truth = self.condition(item.test, frame)
                if truth is not None:
                    self.body(item.body if truth else item.orelse, frame, returned)
                    continue
                left = frame.copy()
                fields = self.root_fields.copy()
                self.body(item.body, left, returned)
                left_fields = self.root_fields
                self.root_fields = fields
                self.body(item.orelse, frame, returned)
                for key, value in left.items():
                    frame[key] = variants(value or (_UNBOUND,), frame.get(key) or (_UNBOUND,))
                for key, value in left_fields.items():
                    self.root_fields[key] = variants(value, self.root_fields.get(key, (_UNBOUND,)))
            elif isinstance(item, ast.For) and not item.orelse:
                sequence = variants(*(self.elements(value) for value in self.value(item.iter, frame)))
                if sequence:
                    self.loop(item, frame, returned, sequence)
            elif isinstance(item, ast.While) and not item.orelse:
                self.condition(item.test, frame)
                self.loop(item, frame, returned)
            elif not isinstance(item, ast.Pass):
                raise UnprovenAudio()

    def condition(self, node, frame):
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            child = self.condition(node.operand, frame)
            return None if child is None else not child
        if (isinstance(node, ast.Compare) and len(node.ops) == 1
                and isinstance(node.ops[0], (ast.In, ast.NotIn))):
            needles = self.scalar(self.value(node.left, frame))
            haystacks = self.value(node.comparators[0], frame)
            result = set()
            for sequence in haystacks:
                groups = sequence.elements if type(sequence) is Sequence else [(v,) for v in self.elements(sequence)]
                self.scalar(variants(*groups))
                for needle in needles:
                    if needle is _SCALAR:
                        return None
                    fixed = type(sequence) is not Sequence or sequence.fixed
                    certain = fixed and any(group and all(item == needle for item in group) for group in groups)
                    possible = any(item is _SCALAR or item == needle for group in groups for item in group)
                    result.add(certain if certain or not possible else None)
            if len(result) == 1 and None not in result:
                found = result.pop()
                return not found if isinstance(node.ops[0], ast.NotIn) else found
            return None
        values = self.value(node, frame)
        result = set()
        for value in values:
            if value is _SCALAR or type(value) is Sequence:
                result.add(None)
            elif self.containers.get(type(value)) is not None or type(value) in self.scalars:
                result.add(bool(value))
            else:
                raise UnprovenAudio()
        return result.pop() if len(result) == 1 else None

    def loop(self, item, frame, returned, sequence=None):
        after = frame.copy()
        if sequence is not None:
            self.bind(item.target, sequence, after)
        self.loop_depth += 1
        try:
            self.body(item.body, after, returned)
        finally:
            self.loop_depth -= 1
        changed = False
        for key, value in after.items():
            before = frame.get(key)
            if before and set(map(id, before)) != set(map(id, value)):
                self.scalar(variants(before, value))
                if len(before) != 1 or before[0] is not _SCALAR:
                    frame[key] = (_SCALAR,)
                    changed = True
        if changed:
            self.loop(item, frame, returned, sequence)

    def function(self, function, args, keywords):
        if (type(function) is not types.FunctionType or getattr(function, "__globals__", None) is not self.store
                or getattr(function, "__closure__", None) or function in self.stack or len(self.stack) >= 8):
            raise UnprovenAudio()
        code = function.__code__
        if code.co_flags & (inspect.CO_GENERATOR | getattr(inspect, "CO_COROUTINE", 0) |
                            getattr(inspect, "CO_ASYNC_GENERATOR", 0)):
            raise UnprovenAudio()
        syntax = function_syntax(function, self.renpy)
        if (not isinstance(syntax, ast.FunctionDef) or syntax.args.vararg or syntax.args.kwarg
                or getattr(syntax.args, "posonlyargs", ())):
            raise UnprovenAudio()
        arguments = inspect.getcallargs(function, *args, **keywords)
        supplied = set(id(value) for value in args + list(keywords.values()))
        frame = dict.fromkeys(code.co_varnames + code.co_cellvars, ())
        frame.update((name, value if id(value) in supplied else (value,)) for name, value in arguments.items())
        self.stack.append(function)
        returned = []
        try:
            self.body(syntax.body, frame, returned)
        finally:
            self.stack.pop()
        return variants(returned) if returned else (None,)
