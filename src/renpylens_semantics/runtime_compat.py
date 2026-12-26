"""The injected kernel runs in both Ren'Py 7 and Ren'Py 8."""
import ast
import io
import os
import sys
import inspect
import types
import re

_OCTAL_PREFIX = re.compile(r'(?<![\w.])0[0-7]')

PY2 = sys.version_info[0] == 2
try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)

if PY2:
    def text(value):
        return value.decode('utf-8') if isinstance(value, bytes) else text_type(value)
else:
    text = str

try:
    from types import SimpleNamespace
except ImportError:
    class SimpleNamespace(object):
        def __init__(self, **values):
            self.__dict__.update(values)


def normalize_speaker_name(value):
    if value is None:
        return ""

    if isinstance(value, (list, tuple, set)):
        parts = []
        seen = set()
        for item in value:
            normalized = normalize_speaker_name(item)
            if normalized and normalized not in seen:
                seen.add(normalized)
                parts.append(normalized)
        if not parts:
            return ""
        if len(parts) == 1:
            return parts[0]
        return " / ".join(parts)

    if not isinstance(value, string_types):
        return ""

    text = value.strip()
    if not text or text in {"[]", "()", "{}", "None"}:
        return ""

    class_match = re.match(r"^<(?:class|type) ['\"](?:[^'\"]*\.)?([^.'\"]+)['\"]>$", text)
    if class_match:
        return ""

    if re.search(r"\bobject at 0x[0-9a-f]+\b", text, re.IGNORECASE):
        return ""
    if re.match(r"^<(?:function|bound method|renpy\.)", text, re.IGNORECASE):
        return ""
    if len(text) > 120:
        return ""

    text = " ".join(text.split())
    return text


def literal_node(value):
    """Build a string or number in the active interpreter's AST format."""
    if hasattr(ast, 'Constant'):
        return ast.Constant(value=value)
    return ast.Str(s=value) if isinstance(value, string_types) else ast.Num(n=value)


def string_literal(node):
    if hasattr(ast, 'Constant'):
        if isinstance(node, ast.Constant) and isinstance(node.value, string_types):
            return node.value
    elif isinstance(node, ast.Str):
        return node.s
    return None


def unparse(node):
    if hasattr(ast, 'unparse'):
        return ast.unparse(node)
    from ._vendor.ast_unparser import Unparser
    stream = io.StringIO()
    Unparser(node, stream)
    return stream.getvalue().strip()


def python_source(value):
    """Normalize legacy Python tokens accepted by Ren'Py, preserving data."""
    value = text(value or '')
    if '<>' not in value and not _OCTAL_PREFIX.search(value):
        return value
    import tokenize
    replacements = []
    previous = None
    try:
        for token in tokenize.generate_tokens(io.StringIO(value).readline):
            spelling, start, end = token[1:4]
            if spelling == '<>':
                replacements.append((start, end, '!='))
            elif spelling == '>' and previous and previous[1] == '<' and previous[3] == start:
                replacements.append((previous[2], end, '!='))
            elif token[0] == tokenize.NUMBER:
                # Python 3 splits an old octal literal into two adjacent
                # number tokens. Python 2 reports it as one number token.
                if (previous and previous[0] == tokenize.NUMBER and previous[3] == start
                        and previous[1].strip('0') == '' and spelling.strip('01234567') == ''):
                    replacements.append((previous[2], end, '0o' + previous[1] + spelling))
                elif (len(spelling) > 1 and spelling.startswith('0') and spelling.strip('0')
                        and spelling.strip('01234567') == ''):
                    replacements.append((start, end, '0o' + spelling[1:]))
            previous = token
    except (tokenize.TokenError, IndentationError):
        return value
    lines = value.splitlines(True)
    for start, end, replacement in reversed(replacements):
        index = start[0] - 1
        lines[index] = lines[index][:start[1]] + replacement + lines[index][end[1]:]
    return ''.join(lines)


def parse_python(value, mode='exec'):
    """Parse a script block with the same outer indentation as Ren'Py."""
    value = python_source(value)
    try:
        return ast.parse(value, mode=mode)
    except IndentationError:
        if mode != 'exec':
            raise
        # Ren'Py compiles indented Python blocks inside a temporary suite.
        # Parsing that suite preserves whitespace inside multiline strings.
        tree = ast.parse('if True:\n' + value)
        tree.body = tree.body[0].body
        ast.increment_lineno(tree, -1)
        return tree


if hasattr(inspect, 'getattr_static'):
    static_attribute = inspect.getattr_static
else:
    _missing = object()

    def static_attribute(value, name, default=_missing):
        """Read dictionaries and native descriptors without invoking properties."""
        result = _missing
        if type(value) is types.ModuleType:
            result = vars(value).get(name, _missing)
        else:
            is_class = isinstance(value, type)
            cls = value if is_class else type(value)
            for base in type.__getattribute__(cls, '__mro__'):
                fields = type.__getattribute__(base, '__dict__')
                if name in fields:
                    result = fields[name]
                    break
            if is_class and result is _missing:
                # Class attributes can also live on the metaclass (notably
                # properties exposing record collections). Return descriptors
                # themselves, just as inspect.getattr_static does.
                for base in type.__getattribute__(type(value), '__mro__'):
                    fields = type.__getattribute__(base, '__dict__')
                    if name not in fields:
                        continue
                    result = fields[name]
                    break
            if not is_class:
                dictionary = None
                for base in type.__getattribute__(cls, '__mro__'):
                    descriptor = type.__getattribute__(base, '__dict__').get('__dict__')
                    if descriptor is not None:
                        if type(descriptor) in (types.GetSetDescriptorType, types.MemberDescriptorType):
                            dictionary = descriptor.__get__(value, cls)
                        break
                if dictionary is not None and name in dictionary and not isinstance(result, property):
                    result = dictionary[name]
        if result is not _missing:
            return result
        if default is not _missing:
            return default
        raise AttributeError(name)


def replace_file(source, target):
    if hasattr(os, 'replace'):
        os.replace(source, target)
    elif os.name == 'nt':
        import ctypes
        if not ctypes.windll.kernel32.MoveFileExW(text(source), text(target), 1):
            raise ctypes.WinError()
    else:
        os.rename(source, target)


def plain_class(value):
    """A class whose metaclass uses native attribute lookup."""
    return (issubclass(type(value), type) and
            static_attribute(type(value), '__getattribute__', None) is type.__getattribute__ and
            static_attribute(type(value), '__getattr__', None) is None)
