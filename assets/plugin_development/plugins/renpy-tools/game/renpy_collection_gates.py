# -*- coding: utf-8 -*-
"""Prove screen-local collection checks from the native entry actions."""
import ast
import copy
import types

from renpylens_semantics.game_sdk import plain_container, function_syntax, source, string_types, Unresolved


def key(node):
    return ast.dump(node)


def expression(text):
    return ast.parse(text, mode='eval').body


def _positive_name(node, name):
    return ((isinstance(node, ast.Name) and node.id == name) or
            (isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And) and
             any(_positive_name(child, name) for child in node.values)))


def _membership(node, entry_id):
    # An alternative that returns True adds availability. A False fallback,
    # or an AND with an additional condition, may express a separate restriction.
    if isinstance(node, ast.IfExp) and source(node.body) == 'True':
        return _membership(node.orelse, entry_id)
    if (not isinstance(node, ast.Compare) or len(node.ops) != 1 or
            not isinstance(node.ops[0], ast.In)):
        return False
    collection = node.comparators[0]
    if not (isinstance(collection, ast.Attribute) and isinstance(collection.value, ast.Name) and
            collection.value.id == 'persistent'):
        return False
    try:
        return ast.literal_eval(node.left) == entry_id
    except (TypeError, ValueError, SyntaxError):
        return False


class CollectionGates(object):
    def __init__(self, renpy, reader, replay_native):
        self.renpy, self.reader, self.replay_native = renpy, reader, replay_native
        self.locals, self.viewers, self.pure = {}, {}, {}

    def read_only_helper(self, name):
        if name in self.pure:
            return self.pure[name]
        self.pure[name] = False
        function = vars(self.renpy.store).get(name)
        if type(function) is not types.FunctionType:
            return False
        tree = function_syntax(function, self.renpy)
        if not isinstance(tree, ast.FunctionDef) or tree.decorator_list:
            return False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if not isinstance(node.func, ast.Name) or not self.read_only_helper(node.func.id):
                    return False
            elif isinstance(node, ast.stmt) and not (node is tree or isinstance(node, (ast.If, ast.Return)) or
                    (isinstance(node, ast.Expr) and isinstance(node.value, ast.Str))):
                return False
            elif isinstance(node, (ast.Lambda, ast.GeneratorExp, ast.ListComp, ast.DictComp, ast.SetComp)):
                return False
            elif isinstance(node, ast.Attribute) and node.attr.startswith('_'):
                return False
        self.pure[name] = True
        return True

    def observe(self, name, item, action, scope):
        if not item.get('loops') or item.get('attribute') != 'action' or item.get('interaction') != 'button':
            return
        guard = expression(item.get('guard') or 'True')
        for alias, text in item.get('locals', {}).items():
            call = expression(text)
            if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or not call.args or
                    not isinstance(call.args[0], ast.Subscript) or not isinstance(call.args[0].value, ast.Name)):
                continue
            row = scope.get(call.args[0].value.id)
            if not plain_container(row) or not isinstance(row, dict):
                continue
            entry_id = dict.get(row, 'id')
            if not isinstance(entry_id, string_types) or not entry_id:
                continue
            try:
                if self.reader.read(call.args[0], scope) != entry_id:
                    continue
                target = self.entry_action(action, scope, row, alias, guard)
                if target is None or not self.read_only_helper(call.func.id):
                    continue
                expanded = self.reader.returned(call, scope)
            except (Unresolved, ValueError, TypeError, SyntaxError):
                continue
            if not _membership(expanded, entry_id):
                continue
            loops = tuple((loop['variable'], key(expression(loop['expression']))) for loop in item['loops'])
            rules = self.locals.setdefault(name, {})
            rules.setdefault((alias, key(call), loops), set()).add(entry_id)
            if target:
                viewer, parameter = target
                viewer_call = copy.deepcopy(call)
                viewer_call.args[0] = ast.Name(id=parameter, ctx=ast.Load())
                self.viewers.setdefault(viewer, {}).setdefault(key(viewer_call), set()).add(entry_id)

    def entry_action(self, action, scope, row, alias, guard):
        for call in ast.walk(action):
            if not isinstance(call, ast.Call):
                continue
            action_name = source(call.func)
            keywords = dict((kw.arg, kw.value) for kw in call.keywords)
            try:
                if action_name == 'Replay' and self.replay_native and call.args:
                    locked = keywords.get('locked')
                    bound = (isinstance(locked, ast.UnaryOp) and isinstance(locked.op, ast.Not) and
                             _positive_name(locked.operand, alias))
                    if (bound or _positive_name(guard, alias)) and self.reader.read(call.args[0], scope) == dict.get(row, 'label'):
                        return ()
                image = dict.get(row, 'image')
                if (action_name == 'Show' and call.args and isinstance(image, string_types) and image and
                        _positive_name(guard, alias)):
                    viewer = self.reader.read(call.args[0], scope)
                    if not isinstance(viewer, string_types):
                        continue
                    for parameter, value in keywords.items():
                        if parameter and self.reader.read(value, scope) == row['id']:
                            return (viewer, parameter)
            except Unresolved:
                continue
        return None

    @staticmethod
    def override(call, ids, gate):
        return expression('((%s) and (%s) in %r) or (%s)' %
                          (gate, source(call.args[0]), tuple(sorted(ids)), source(call)))
