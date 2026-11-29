"""A small data-only evaluator for script conditions and assignments.

Unknown values stop lookahead; game Lua and arbitrary Python are never run.
"""
import ast
import operator
import re


class UnknownExpression(ValueError):
    pass


_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod}
_COMPARE = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
            ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
_LEXEME = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|~=|\b(?:true|false|nil)\b''')


def python_expression(source):
    """Translate Lua keywords without rewriting quoted script strings."""
    replacements = {'true': 'True', 'false': 'False', 'nil': 'None', '~=': '!='}
    return _LEXEME.sub(lambda m: replacements.get(m[0], m[0]), str(source))


def truth(value):
    # Lua considers 0 and the empty string true.
    return value is not None and value is not False


def expression(source, variables, *, lua=True):
    source = python_expression(source)
    try:
        root = ast.parse(source.strip(), mode='eval').body
    except SyntaxError as exc:
        raise UnknownExpression(source) from exc

    is_true = truth if lua else bool

    def visit(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool, type(None))):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in variables:
                raise UnknownExpression(node.id)
            return variables[node.id]
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            key = node.value.id + '.' + node.attr
            if key not in variables:
                raise UnknownExpression(key)
            return variables[key]
        if isinstance(node, ast.UnaryOp):
            value = visit(node.operand)
            if isinstance(node.op, ast.Not): return not is_true(value)
            if isinstance(node.op, ast.USub): return -value
            if isinstance(node.op, ast.UAdd): return +value
        if isinstance(node, ast.BoolOp):
            value = visit(node.values[0])
            for child in node.values[1:]:
                if (isinstance(node.op, ast.And) and not is_true(value)) or (isinstance(node.op, ast.Or) and is_true(value)):
                    break
                value = visit(child)
            return value
        if isinstance(node, ast.BinOp):
            operations = _BINARY
            if not lua:
                operations = {**operations, ast.BitAnd:operator.and_, ast.BitOr:operator.or_,
                              ast.BitXor:operator.xor, ast.LShift:operator.lshift, ast.RShift:operator.rshift,
                              ast.Div:lambda a,b:int(a/b)}
            if type(node.op) in operations:
                return operations[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, ast.Compare):
            left = visit(node.left)
            for op, rhs in zip(node.ops, node.comparators):
                if type(op) not in _COMPARE: raise UnknownExpression(source)
                right = visit(rhs)
                if not _COMPARE[type(op)](left, right): return False
                left = right
            return True
        raise UnknownExpression(source)

    try:
        return visit(root)
    except (TypeError, ArithmeticError) as exc:
        raise UnknownExpression(source) from exc

