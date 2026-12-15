"""One script text source for live dialogue, shadow prediction and bulk scan."""
import ast
import re

from .function_source import function_syntax

try:
    string_types = (basestring,)
except NameError:
    string_types = (str,)


def template_fields(renpy, text):
    """Read interpolation expressions with the engine's bracket escaping rules."""
    parser = getattr(getattr(renpy, 'substitutions', None), 'parse', None)
    if parser is not None:
        try:
            return [{'source': field, 'conversion': conversion or '', 'format': spec or ''}
                    for _, field, conversion, spec in parser(text) if field]
        except (ValueError, SyntaxError):
            return []
    return [{'source': match.group(1), 'conversion': '', 'format': ''}
            for match in re.finditer(r'(?<!\[)\[([^\[\]]+)\]', text)]


def filtered_text(renpy, text):
    """Interpret common pure text filters without invoking game Python."""
    function = getattr(getattr(renpy, "config", None), "say_menu_text_filter", None)
    if function is None:
        return text
    syntax = function_syntax(function, renpy)
    if syntax is None:
        return text
    arguments = syntax.args.args
    if len(arguments) != 1:
        return text
    name = getattr(arguments[0], "arg", getattr(arguments[0], "id", ""))
    globals_dict = getattr(function, "__globals__", getattr(function, "func_globals", {}))

    def value(node):
        if isinstance(node, ast.Name) and node.id == name:
            return text
        if type(node).__name__ in ("Str", "Num", "Constant"):
            return ast.literal_eval(node)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return value(node.left) + value(node.right)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if globals_dict.get(node.value.id) is re and node.attr in ("I", "IGNORECASE", "M", "MULTILINE", "S", "DOTALL"):
                return getattr(re, node.attr)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if getattr(node, "starargs", None) or getattr(node, "kwargs", None) or any(k.arg is None for k in node.keywords):
                raise ValueError("dynamic-filter-call")
            args = [value(item) for item in node.args]
            kwargs = dict((item.arg, value(item.value)) for item in node.keywords)
            receiver = node.func.value
            if isinstance(receiver, ast.Name) and globals_dict.get(receiver.id) is re and node.func.attr == "sub":
                # Only literal replacement strings: no replacement callbacks.
                replacement = args[1] if len(args) > 1 else kwargs.get("repl")
                if not isinstance(replacement, string_types):
                    raise ValueError("filter-callback")
                return re.sub(*args, **kwargs)
            receiver = value(receiver)
            if isinstance(receiver, string_types) and node.func.attr in ("replace", "strip", "lstrip", "rstrip", "lower", "upper"):
                return getattr(receiver, node.func.attr)(*args, **kwargs)
        raise ValueError("unknown-text-filter")

    try:
        if isinstance(syntax, ast.Lambda):
            return value(syntax.body)
        body = [item for item in syntax.body if not (isinstance(item, ast.Expr)
                and type(item.value).__name__ in ("Str", "Constant")
                and isinstance(ast.literal_eval(item.value), string_types))]
        if len(body) == 1 and isinstance(body[0], ast.Return):
            return value(body[0].value)
    except (ValueError, TypeError, re.error, IndexError):
        pass
    return text


def character_properties(renpy, character):
    kind = type(character)
    if kind.__module__ == "renpy.character":
        return character.__dict__
    store = getattr(getattr(renpy, "store", None), "__dict__", {})
    if kind is store.get("NVLCharacter"):
        add = kind.__dict__.get("do_add")
        code = getattr(add, "__code__", getattr(add, "func_code", None))
        filename = getattr(code, "co_filename", "").replace("\\", "/")
        if filename.endswith(("renpy/common/00nvl_mode.rpy", "renpy/common/00nvl_mode.rpyc")):
            return character.__dict__
    return None


def say_segment(renpy, statement, clean, displayed=None, styled=None):
    """Keep character affixes out of the translation key, but preserve display."""
    raw = getattr(statement, "what", "") or ""
    filtered = filtered_text(renpy, raw)
    source = clean(filtered)
    character = getattr(renpy, "store", None)
    character = getattr(character, "__dict__", {}).get(getattr(statement, "who", None) or "narrator")
    properties = character_properties(renpy, character) or {}
    prefix = clean(properties.get("what_prefix", ""), strip=False)
    suffix = clean(properties.get("what_suffix", ""), strip=False)
    expected = (prefix + source + suffix).strip()
    if displayed is None:
        displayed = expected
    elif displayed != expected:
        # An unsupported filter or custom character changed the actual content.
        # Keep that content rather than reusing a translation for different words.
        source, prefix, suffix = displayed, "", ""
    styled_source = styled(filtered) if styled and ('{' in filtered or getattr(renpy, '_renpylens_fonts_enabled', False)) else filtered
    styled_line = properties.get("what_prefix", "") + filtered + properties.get("what_suffix", "")
    result = {"source": source, "what": source, "display_text": displayed,
            "display_prefix": prefix, "display_suffix": suffix,
            "italic": styled_line.strip().startswith("{i}") and styled_line.strip().endswith("{/i}")}
    if getattr(renpy,'_renpylens_fonts_enabled',False):
        from .typography import capture
        result['typography'] = capture(renpy,styled_source,source,statement)
    from .text_markup import capture_ranges
    typography=capture_ranges(styled_source,source,result.get('typography',{}))
    if typography:
        result['typography']=typography
    return result
