"""Extract guarded display calls from Python syntax."""
import ast

from .expressions import source


def python_text_sites(body):
    """Extract guarded display calls from syntax, excluding nested definitions."""
    result = []

    def visit(item, guard='True', context=None):
        if isinstance(item, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
            return
        if isinstance(item, ast.If) or isinstance(item, ast.IfExp):
            visit(item.test, guard, context)
            yes = item.body if isinstance(item.body, list) else [item.body]
            no = item.orelse if isinstance(item.orelse, list) else [item.orelse]
            for child in yes:
                visit(child, '(%s) and (%s)' % (guard, source(item.test)), context)
            for child in no:
                visit(child, '(%s) and not (%s)' % (guard, source(item.test)), context)
            return
        if isinstance(item, ast.BoolOp):
            terms = [guard]
            for child in item.values:
                visit(child, ' and '.join(terms), context)
                terms.append('(%s)' % source(child) if isinstance(item.op, ast.And) else 'not (%s)' % source(child))
            return
        if isinstance(item, (ast.For, ast.While)):
            context = {'loop': source(item.iter if isinstance(item, ast.For) else item.test)}
        if isinstance(item, ast.Call):
            name = source(item.func)
            index = 1 if name == 'renpy.say' else 0 if name in ('renpy.input', 'renpy.notify') else None
            if index is not None:
                text = item.args[index] if len(item.args) > index else next((keyword.value for keyword in item.keywords
                    if keyword.arg == ('what' if index == 1 else 'message' if name == 'renpy.notify' else 'prompt')), None)
                if text is not None:
                    details = dict(context or {})
                    details['output'] = 'notification' if name == 'renpy.notify' else 'input' if name == 'renpy.input' else 'dialogue'
                    result.append({'source': source(text), 'guard': guard, 'context': details})
        for child in ast.iter_child_nodes(item):
            visit(child, guard, context)
    for item in body:
        visit(item)
    return result
