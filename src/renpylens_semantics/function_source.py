"""Read Python function syntax, including functions inside archived .rpy files."""
import ast
import inspect
import textwrap


_syntax_cache = {}
_script_sources = {}


def _script_syntax(code, renpy):
    """Compiled scripts retain Python source even when the .rpy is absent."""
    script = getattr(getattr(renpy, 'game', None), 'script', None)
    if script is None:
        return None
    key = id(script)
    if key not in _script_sources:
        from .renpy_adapter import all_nodes
        codes = list(getattr(script, 'all_pycode', ()) or ())
        pending = all_nodes(renpy)
        seen = set()
        for node in pending:
            if id(node) in seen:
                continue
            seen.add(id(node))
            if type(node).__name__ == 'Init':
                pending.extend(getattr(node, 'block', ()) or ())
            value = getattr(node, 'code', None)
            if value is not None:
                codes.append(value)
        index = {}
        for value in codes:
            text = getattr(value, 'source', None)
            if not text or ('def ' not in text and 'lambda' not in text):
                continue
            location = getattr(value, 'location', ())
            filename = getattr(value, 'filename', '') or (location[0] if location else '')
            line = getattr(value, 'linenumber', 0) or (location[1] if len(location) > 1 else 1)
            try:
                tree = ast.parse(textwrap.dedent(text))
            except (SyntaxError, ValueError):
                continue
            for syntax in ast.walk(tree):
                if isinstance(syntax, (ast.FunctionDef, ast.Lambda)):
                    first = min([syntax.lineno] + [item.lineno for item in getattr(syntax, 'decorator_list', ())])
                    name = syntax.name if isinstance(syntax, ast.FunctionDef) else '<lambda>'
                    index[(filename.replace('\\', '/'), line + first - 1, name)] = syntax
        _script_sources[key] = (script, index)
    filename = code.co_filename.replace('\\', '/')
    return _script_sources[key][1].get((filename, code.co_firstlineno, code.co_name))


def function_syntax(function, renpy):
    code = getattr(function, "__code__", getattr(function, "func_code", None))
    if code is None:
        return None
    if code in _syntax_cache:
        return _syntax_cache[code]
    _syntax_cache[code] = None
    syntax = None
    try:
        source = textwrap.dedent(inspect.getsource(function))
    except (IOError, OSError, TypeError):
        syntax = _script_syntax(code, renpy)
        if syntax is not None:
            _syntax_cache[code] = syntax
            return syntax
        loader = getattr(getattr(renpy, "loader", None), "load", None)
        if loader is None:
            return None
        try:
            filename = code.co_filename.replace("\\", "/")
            if filename.startswith("game/"):
                filename = filename[5:]
            stream = loader(filename)
            try:
                lines = stream.read().decode("utf-8").lstrip(u"\ufeff").splitlines()
            finally:
                stream.close()
            start = code.co_firstlineno - 1
            first = lines[start]
            indent = len(first) - len(first.lstrip())
            end = start + 1
            while end < len(lines):
                line = lines[end]
                if line.strip() and len(line) - len(line.lstrip()) <= indent:
                    break
                end += 1
            source = textwrap.dedent("\n".join(lines[start:end]))
            if code.co_name == "<lambda>":
                # Continuation lines (including the closing parenthesis) need
                # not be indented more than a Ren'Py define statement.
                while end <= len(lines):
                    source = textwrap.dedent("\n".join(lines[start:end]))
                    try:
                        ast.parse(source[source.index("lambda"):], mode="eval")
                        break
                    except SyntaxError:
                        end += 1
        except (IOError, OSError, UnicodeError, IndexError):
            return None
    try:
        # Ren'Py's define statement can contain a lambda rather than a def.
        if code.co_name == "<lambda>" and "lambda" in source:
            source = source[source.index("lambda"):]
            syntax = ast.parse(source, mode="eval").body
        else:
            tree = ast.parse(source)
            syntax = next((item for item in tree.body if isinstance(item, ast.FunctionDef)), None)
    except (SyntaxError, ValueError):
        pass
    _syntax_cache[code] = syntax
    return syntax
