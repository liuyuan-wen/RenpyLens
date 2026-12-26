"""Ren'Py boundary helpers, script identity, and AST traversal."""

import ast
import hashlib
from .runtime_compat import static_attribute, string_literal, string_types, text as text_value, unparse
import json
import os
import re
import types

from .model import NodeRef, stable_digest
from .symbols import parameter_names


def node_kind(node):
    return type(node).__name__ if node is not None else ""


def lookup(renpy, label):
    try:
        return renpy.game.script.lookup(label)
    except Exception:
        return None


def _name_path(value):
    if isinstance(value, (tuple, list)) and value:
        return value[0]
    text = text_value(value or "")
    match = re.match(r"^\(?['\"]([^'\"]+)['\"]", text)
    return match.group(1) if match else ""


def canonical_path(path, gamedir=""):
    path = text_value(path or "").replace("\\", "/")
    if gamedir and os.path.isabs(path):
        try:
            path = os.path.relpath(path, gamedir).replace("\\", "/")
        except ValueError:
            pass
    while path.startswith("./"):
        path = path[2:]
    if path.lower().startswith("game/"):
        path = path[5:]
    # Canonical source identities use one spelling for both compiled and
    # source scripts, including games that use an upper-case extension.
    if path.lower().endswith(".rpyc"):
        path = path[:-5] + ".rpy"
    elif path.lower().endswith(".rpy"):
        path = path[:-4] + ".rpy"
    return path


def node_source_path(node, gamedir=""):
    name_path = _name_path(getattr(node, "name", ""))
    filename = getattr(node, "filename", "")
    if filename:
        return canonical_path(filename, gamedir)
    return canonical_path(name_path, gamedir)


def all_nodes(renpy):
    statements = list(getattr(renpy.game.script, "all_stmts", None) or [])
    seen = set(id(node) for node in statements)
    index = 0
    while index < len(statements):
        node = statements[index]
        index += 1
        related = [getattr(node, "next", None)]
        kind = node_kind(node)
        if kind in ("Label", "While", "Translate"):
            related.extend(getattr(node, "block", None) or [])
        elif kind == "If":
            for _condition, block in getattr(node, "entries", None) or []:
                related.extend(block or [])
        elif kind == "Menu":
            for item in getattr(node, "items", None) or []:
                if item and len(item) >= 3:
                    related.extend(item[2] or [])
        elif kind == 'UserStatement':
            related.extend(child for _slot, child in _children(node))
        for child in related:
            if child is not None and id(child) not in seen:
                seen.add(id(child))
                statements.append(child)
    return statements


def initialization_nodes(nodes):
    """Find init execution by AST containment, independently of filenames."""
    pending = [child for node in nodes if node_kind(node) == 'Init'
               for child in (getattr(node, 'block', None) or ())]
    seen = set()
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        pending.extend(child for _slot, child in _children(node))
        if node_kind(node) == 'Init':
            pending.extend(getattr(node, 'block', None) or ())
    return seen


def initialization_label_targets(nodes, label_names, limit=4096):
    """Resolve indexed label calls backed by a statically registered container.

    Ren'Py plugins commonly build a label registry during ``init python`` and
    later select one entry with an expression such as ``routes[index]``.  The
    registration itself is authoritative topology evidence even though the
    selected index is only known at runtime.
    """
    label_names = set(str(name) for name in label_names)
    initialization = initialization_nodes(nodes)
    registries = {}
    invalid = set()
    count = [0]

    def path(node):
        if isinstance(node, ast.Name):
            return ('name', node.id)
        if isinstance(node, ast.Attribute):
            parent = path(node.value)
            return ('attribute', parent, node.attr) if parent is not None else None
        return None

    def strings(node):
        try:
            value = ast.literal_eval(node)
        except (ValueError, TypeError):
            return None
        if isinstance(value, string_types):
            return [str(value)]
        if isinstance(value, (list, tuple, set)) and all(
                isinstance(item, string_types) for item in value):
            return [str(item) for item in value]
        return None

    for node in nodes:
        if node_kind(node) != 'Python':
            continue
        try:
            tree = ast.parse(str(getattr(getattr(node, 'code', None), 'source', '') or ''))
        except (SyntaxError, TypeError):
            continue
        for expression in ast.walk(tree):
            if not isinstance(expression, ast.Call) or not isinstance(expression.func, ast.Attribute):
                continue
            registry = path(expression.func.value)
            method = expression.func.attr
            if registry is None or method not in ('append', 'add', 'extend', 'update', 'insert'):
                continue
            values = None
            if method in ('append', 'add') and len(expression.args) == 1:
                values = strings(expression.args[0])
            elif method in ('extend', 'update') and len(expression.args) == 1:
                values = strings(expression.args[0])
            elif method == 'insert' and len(expression.args) == 2:
                values = strings(expression.args[1])
            if id(node) not in initialization or values is None:
                invalid.add(registry)
                continue
            bucket = registries.setdefault(registry, [])
            for value in values:
                if value in label_names and value not in bucket:
                    bucket.append(value)
                    count[0] += 1
                    if count[0] > limit:
                        return {}

    registries = dict((key, tuple(values)) for key, values in registries.items()
                      if key not in invalid and values)
    result = {}
    for node in nodes:
        kind = node_kind(node)
        if kind not in ('Call', 'Jump') or not getattr(node, 'expression', False):
            continue
        source = str(getattr(node, 'label' if kind == 'Call' else 'target', '') or '')
        try:
            expression = ast.parse(source, mode='eval').body
        except (SyntaxError, TypeError):
            continue
        if isinstance(expression, ast.Subscript):
            targets = registries.get(path(expression.value), ())
            if targets:
                result[id(node)] = targets
    return result


def runtime_registered_label_targets(nodes, label_names, registry, limit=4096):
    """Find labels whose values are stored by a runtime registration call.

    Event systems often enqueue a literal label through a helper function or
    an object method. A registration is accepted only when a callee's data
    flow carries that argument into a global container or the receiver's
    persistent state. The call remains deferred; this evidence marks the
    destination as a runtime entry and does not create immediate control flow.
    """
    from .function_source import function_syntax

    known_labels = set(str(name) for name in label_names)
    annotated_assignment = getattr(ast, 'AnnAssign', ())
    store_values = registry.store_namespace()
    adding_mutators = frozenset(('append', 'extend', 'insert', 'add',
                                 'update', 'setdefault'))
    method_index = {}
    for value in store_values.values():
        if type(value) is not type:
            continue
        for base in type.__getattribute__(value, '__mro__'):
            for name, member in type.__getattribute__(base, '__dict__').items():
                if type(member) is types.FunctionType:
                    bucket = method_index.setdefault(name, {})
                    code = getattr(member, '__code__', getattr(member, 'func_code', member))
                    bucket[code] = member

    sink_cache = {}

    def argument_name(argument):
        return getattr(argument, 'arg', getattr(argument, 'id', ''))

    def root_name(expression):
        while isinstance(expression, (ast.Attribute, ast.Subscript)):
            expression = expression.value
        return expression.id if isinstance(expression, ast.Name) else ''

    def expression_path(expression):
        if isinstance(expression, ast.Name):
            return expression.id
        if isinstance(expression, ast.Attribute):
            parent = expression_path(expression.value)
            return (parent + '.' + expression.attr) if parent else ''
        if isinstance(expression, ast.Subscript):
            return expression_path(expression.value)
        return ''

    control_names = frozenset(('call', 'jump', 'call_in_new_context',
                               'invoke_in_new_context'))

    def control_call(call):
        return (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == 'renpy'
                and call.func.attr in control_names and bool(call.args))

    classes = []
    functions = []
    seen_classes = set()
    seen_functions = set()
    for value in store_values.values():
        if type(value) is types.FunctionType and value not in seen_functions:
            seen_functions.add(value)
            functions.append((None, value))
        if type(value) is not type or value in seen_classes:
            continue
        seen_classes.add(value)
        classes.append(value)
        for base in type.__getattribute__(value, '__mro__'):
            for member in type.__getattribute__(base, '__dict__').values():
                if type(member) is types.FunctionType and member not in seen_functions:
                    seen_functions.add(member)
                    functions.append((value, member))

    control_target_fields = {}
    generic_control_fields = set()
    control_collections = set()
    for owner, function in functions:
        syntax = function_syntax(function, registry.renpy)
        if not isinstance(syntax, ast.FunctionDef):
            continue
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        receiver = argument_name(positional[0]) if owner is not None and positional else ''
        for item in ast.walk(syntax):
            if not control_call(item):
                continue
            target = item.args[0]
            field = (target if isinstance(target, ast.Attribute) else
                     target.value if isinstance(target, ast.Subscript)
                     and isinstance(target.value, ast.Attribute) else None)
            if field is not None:
                if receiver and root_name(field) == receiver:
                    control_target_fields.setdefault(owner, set()).add(field.attr)
                elif root_name(field) not in ('', 'renpy'):
                    generic_control_fields.add(field.attr)
            if isinstance(target, ast.Subscript):
                target_path = expression_path(target.value)
                if root_name(target.value) in store_values and target_path:
                    control_collections.add(target_path)

    for cls in classes:
        initializer = static_attribute(cls, '__init__', None)
        syntax = function_syntax(initializer, registry.renpy) if type(initializer) is types.FunctionType else None
        if not isinstance(syntax, ast.FunctionDef):
            continue
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        receiver = argument_name(positional[0]) if positional else ''
        if not receiver:
            continue
        for item in ast.walk(syntax):
            targets = item.targets if isinstance(item, ast.Assign) else (
                (item.target,) if isinstance(item, annotated_assignment) else ())
            for target in targets:
                if (isinstance(target, ast.Attribute) and root_name(target) == receiver
                        and target.attr in generic_control_fields):
                    control_target_fields.setdefault(cls, set()).add(target.attr)

    constructor_target_parameters = {}
    for cls, fields in control_target_fields.items():
        initializer = static_attribute(cls, '__init__', None)
        syntax = function_syntax(initializer, registry.renpy) if type(initializer) is types.FunctionType else None
        if not isinstance(syntax, ast.FunctionDef):
            continue
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        parameters = [argument_name(item) for item in positional]
        if not parameters:
            continue
        receiver = parameters[0]
        parameter_set = set(parameters[1:])
        dependencies = dict((name, set((name,))) for name in parameter_set)
        assignments = {}
        target_values = []
        for item in ast.walk(syntax):
            if isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name):
                        assignments.setdefault(target.id, []).append(item.value)
                    elif (isinstance(target, ast.Attribute)
                          and root_name(target) == receiver and target.attr in fields):
                        target_values.append(item.value)
            elif isinstance(item, annotated_assignment) and item.value is not None:
                if isinstance(item.target, ast.Name):
                    assignments.setdefault(item.target.id, []).append(item.value)
                elif (isinstance(item.target, ast.Attribute)
                      and root_name(item.target) == receiver and item.target.attr in fields):
                    target_values.append(item.value)

        def constructor_dependencies(expression):
            if isinstance(expression, ast.Name):
                return set(dependencies.get(expression.id, ()))
            result = set()
            for child in ast.iter_child_nodes(expression):
                result.update(constructor_dependencies(child))
            return result

        for unused in range(len(assignments) + 1):
            changed = False
            for name, expressions in assignments.items():
                values = set(dependencies.get(name, ()))
                for expression in expressions:
                    values.update(constructor_dependencies(expression))
                if values != dependencies.get(name, set()):
                    dependencies[name] = values
                    changed = True
            if not changed:
                break
        targets = set()
        for expression in target_values:
            targets.update(constructor_dependencies(expression))
        targets.intersection_update(parameter_set)
        if targets:
            constructor_target_parameters[cls] = targets

    def container_values(expression):
        try:
            value = registry.value(expression, store_values)
            kind = type(value).__name__
            if isinstance(value, dict) or kind == 'RevertableDict':
                return list(value.values())
            if isinstance(value, (list, tuple, set)) or kind in ('RevertableList', 'RevertableSet'):
                return list(value)
        except (AttributeError, TypeError, ValueError):
            pass
        return ()

    def contains_target_constructor(expression):
        if isinstance(expression, ast.Call):
            candidate = registry.value(expression.func, store_values)
            if type(candidate) is type and candidate in control_target_fields:
                return True
        return any(contains_target_constructor(child)
                   for child in ast.iter_child_nodes(expression))

    target_object_collections = set()
    for node in nodes:
        if node_kind(node) not in ('Python', 'Define', 'Default'):
            continue
        source_text = str(getattr(getattr(node, 'code', None), 'source', '') or '')
        try:
            tree = ast.parse(source_text)
        except (SyntaxError, TypeError, ValueError):
            continue
        class CollectionWrites(ast.NodeVisitor):
            def visit_FunctionDef(self, item):
                pass

            def visit_ClassDef(self, item):
                pass

            def visit_Lambda(self, item):
                pass

            def visit_Assign(self, item):
                if contains_target_constructor(item.value):
                    for target in item.targets:
                        target_path = expression_path(target)
                        if target_path:
                            target_object_collections.add(target_path)
                self.visit(item.value)

            def visit_AnnAssign(self, item):
                if item.value is not None and contains_target_constructor(item.value):
                    target_path = expression_path(item.target)
                    if target_path:
                        target_object_collections.add(target_path)
                    self.visit(item.value)

            def visit_Call(self, item):
                if (isinstance(item.func, ast.Attribute)
                        and item.func.attr in adding_mutators
                        and any(contains_target_constructor(argument) for argument in item.args)):
                    target_path = expression_path(item.func.value)
                    if target_path:
                        target_object_collections.add(target_path)
                self.generic_visit(item)

        visitor = CollectionWrites()
        for statement in tree.body:
            visitor.visit(statement)

    def target_data(expression, assignments=None, active=None):
        assignments = assignments or {}
        active = active or set()
        if isinstance(expression, ast.Name) and expression.id in assignments:
            if expression.id in active:
                return False
            nested = set(active)
            nested.add(expression.id)
            return any(target_data(value, assignments, nested)
                       for value in assignments[expression.id])
        if isinstance(expression, ast.Call):
            candidate = registry.value(expression.func, store_values)
            if type(candidate) is type and candidate in control_target_fields:
                return True
        if isinstance(expression, ast.Subscript):
            if expression_path(expression.value) in target_object_collections:
                return True
            values = container_values(expression.value)
            if values and any(type(value) in control_target_fields for value in values):
                return True
        return any(target_data(child, assignments, active)
                   for child in ast.iter_child_nodes(expression))

    def sink_parameters(function, method):
        key = (function, method)
        if key in sink_cache:
            return sink_cache[key]
        syntax = function_syntax(function, registry.renpy)
        if not isinstance(syntax, ast.FunctionDef):
            sink_cache[key] = ((), ())
            return sink_cache[key]
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        parameters = [argument_name(item) for item in positional]
        parameters += [argument_name(item) for item in getattr(syntax.args, 'kwonlyargs', ())]
        parameter_set = set(parameters)
        global_names = set()
        assigned_names = set()

        class Scope(ast.NodeVisitor):
            def visit_Global(self, node):
                global_names.update(node.names)

            def visit_Nonlocal(self, node):
                global_names.update(node.names)

            def visit_Name(self, node):
                if isinstance(node.ctx, ast.Store):
                    assigned_names.add(node.id)

            def visit_FunctionDef(self, node):
                assigned_names.add(node.name)

            def visit_ClassDef(self, node):
                assigned_names.add(node.name)

            def visit_Lambda(self, node):
                pass

        scope = Scope()
        for statement in syntax.body:
            scope.visit(statement)
        local_names = (assigned_names | parameter_set) - global_names
        dependencies = dict((name, set((name,))) for name in parameters)
        assignments = {}
        sink_expressions = []
        receiver_parameter = parameters[0] if method and parameters else ''

        def persistent(expression):
            root = root_name(expression)
            return bool(root) and (root not in local_names or root == receiver_parameter)

        def assigned_targets(target):
            if isinstance(target, ast.Name):
                return (target.id,)
            if isinstance(target, (ast.Tuple, ast.List)):
                return tuple(name for item in target.elts for name in assigned_targets(item))
            return ()

        class Flow(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                pass

            def visit_ClassDef(self, node):
                pass

            def visit_Lambda(self, node):
                pass

            def visit_Assign(self, node):
                for target in node.targets:
                    for name in assigned_targets(target):
                        assignments.setdefault(name, []).append(node.value)
                    if isinstance(target, (ast.Attribute, ast.Subscript)) and persistent(target):
                        sink_expressions.append((target, node.value))
                self.visit(node.value)

            def visit_AnnAssign(self, node):
                if node.value is None:
                    return
                for name in assigned_targets(node.target):
                    assignments.setdefault(name, []).append(node.value)
                if isinstance(node.target, (ast.Attribute, ast.Subscript)) and persistent(node.target):
                    sink_expressions.append((node.target, node.value))
                self.visit(node.value)

            def visit_AugAssign(self, node):
                for name in assigned_targets(node.target):
                    assignments.setdefault(name, []).append(node.value)
                self.visit(node.value)

            def visit_For(self, node):
                for name in assigned_targets(node.target):
                    assignments.setdefault(name, []).append(node.iter)
                self.generic_visit(node)

            def visit_Call(self, node):
                if (isinstance(node.func, ast.Attribute)
                        and node.func.attr in adding_mutators
                        and persistent(node.func.value)):
                    sink_expressions.extend((node.func.value, argument)
                                            for argument in node.args)
                    sink_expressions.extend((node.func.value, keyword.value)
                                            for keyword in node.keywords
                                            if keyword.arg is not None)
                self.generic_visit(node)

        flow = Flow()
        for statement in syntax.body:
            flow.visit(statement)

        def expression_dependencies(expression):
            if isinstance(expression, ast.Name):
                return set(dependencies.get(expression.id, ()))
            if isinstance(expression, (ast.Lambda, ast.FunctionDef, ast.ClassDef)):
                return set()
            result = set()
            for child in ast.iter_child_nodes(expression):
                result.update(expression_dependencies(child))
            return result

        for unused in range(len(assignments) + 1):
            changed = False
            for name, expressions in assignments.items():
                values = set(dependencies.get(name, ()))
                for expression in expressions:
                    values.update(expression_dependencies(expression))
                if values != dependencies.get(name, set()):
                    dependencies[name] = values
                    changed = True
            if not changed:
                break
        persistent_parameters = set()
        target_parameters = set()
        for receiver, expression in sink_expressions:
            values = expression_dependencies(expression)
            persistent_parameters.update(values)
            if (expression_path(receiver) in control_collections
                    or target_data(expression, assignments)):
                target_parameters.update(values)
        persistent_parameters.intersection_update(parameter_set)
        target_parameters.intersection_update(parameter_set)
        sink_cache[key] = (tuple(sorted(persistent_parameters)),
                           tuple(sorted(target_parameters)))
        return sink_cache[key]

    def local_names_for(tree):
        root = tree.body[0] if (isinstance(tree, ast.Module) and len(tree.body) == 1
                                and isinstance(tree.body[0], ast.FunctionDef)) else None
        if root is None:
            return set(), list(tree.body)
        names = set(argument_name(item) for item in
                    list(getattr(root.args, 'posonlyargs', ())) + list(root.args.args)
                    + list(getattr(root.args, 'kwonlyargs', ())))

        class Locals(ast.NodeVisitor):
            def visit_Name(self, node):
                if isinstance(node.ctx, ast.Store):
                    names.add(node.id)

            def visit_FunctionDef(self, node):
                names.add(node.name)

            def visit_ClassDef(self, node):
                names.add(node.name)

            def visit_Lambda(self, node):
                pass

        visitor = Locals()
        for statement in root.body:
            visitor.visit(statement)
        return names, list(root.body)

    def calls_in(statements):
        calls = []

        class Calls(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                pass

            def visit_ClassDef(self, node):
                pass

            def visit_Lambda(self, node):
                pass

            def visit_Call(self, node):
                calls.append(node)
                self.generic_visit(node)

        visitor = Calls()
        for statement in statements:
            visitor.visit(statement)
        return calls

    def labels_in(expression):
        result = set()
        for item in ast.walk(expression):
            value = string_literal(item)
            if value in known_labels:
                result.add(value)
        if isinstance(expression, (ast.Name, ast.Attribute)):
            value, known = registry.scalar_expression_value(expression, known_labels)
            if known and isinstance(value, string_types) and value in known_labels:
                result.add(str(value))
        return result

    def bound_call_arguments(call, syntax, implicit_receiver=False):
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        positional_names = [argument_name(item) for item in positional]
        keyword_names = [argument_name(item) for item in getattr(syntax.args, 'kwonlyargs', ())]
        arguments = list(call.args)
        if implicit_receiver and positional_names:
            positional_names = positional_names[1:]
        if len(arguments) > len(positional_names):
            return None
        bound = dict(zip(positional_names, arguments))
        for keyword in call.keywords:
            if (keyword.arg is None or keyword.arg in bound
                    or keyword.arg not in positional_names + keyword_names):
                return None
            bound[keyword.arg] = keyword.value
        defaults = list(syntax.args.defaults)
        default_names = ([argument_name(item) for item in positional]
                         [len(positional) - len(defaults):])
        for name, expression in zip(default_names, defaults):
            if not implicit_receiver or name != argument_name(positional[0]):
                bound.setdefault(name, expression)
        for argument, expression in zip(getattr(syntax.args, 'kwonlyargs', ()),
                                        getattr(syntax.args, 'kw_defaults', ())):
            if expression is not None:
                bound.setdefault(argument_name(argument), expression)
        return bound

    def control_labels_in(expression):
        result = set()
        if isinstance(expression, ast.Call):
            candidate = registry.value(expression.func, store_values)
            parameters = (constructor_target_parameters.get(candidate, ())
                          if type(candidate) is type else ())
            if parameters:
                initializer = static_attribute(candidate, '__init__', None)
                syntax = function_syntax(initializer, registry.renpy)
                bound = bound_call_arguments(expression, syntax, True)
                if bound is not None:
                    for parameter in parameters:
                        if parameter in bound:
                            result.update(labels_in(bound[parameter]))
        if isinstance(expression, ast.Subscript) and target_data(expression):
            result.update(labels_in(expression))
        for child in ast.iter_child_nodes(expression):
            result.update(control_labels_in(child))
        return result

    def callable_for(call, caller_locals, store_scope=False):
        root = root_name(call.func)
        if root in caller_locals:
            return None, False
        candidate = registry.value(call.func, store_values)
        method = False
        if type(candidate) is types.FunctionType and isinstance(call.func, ast.Attribute):
            receiver = registry.value(call.func.value, store_values)
            method = (receiver is not None and not isinstance(receiver, (types.ModuleType, type))
                      and static_attribute(type(receiver), call.func.attr, None) is candidate)
        if type(candidate) is not types.FunctionType and isinstance(call.func, ast.Attribute):
            receiver_root = root_name(call.func.value)
            if (receiver_root in caller_locals
                    or receiver_root not in store_values and not store_scope):
                return None, False
            candidates = method_index.get(call.func.attr, {})
            if len(candidates) == 1:
                candidate = next(iter(candidates.values()))
                method = True
        return (candidate, method) if type(candidate) is types.FunctionType else (None, False)

    def sources():
        for node in nodes:
            if node_kind(node) in ('Python', 'Define', 'Default'):
                value = str(getattr(getattr(node, 'code', None), 'source', '') or '')
                if value:
                    yield value, node_kind(node) in ('Define', 'Default'), node_kind(node) == 'Python'
        for summary in registry.summaries.values():
            value = summary.get('source', '')
            if value:
                yield value, False, False

    seen_sources = set()
    result = {}
    for source_text, declaration, python_source in sources():
        fingerprint = (declaration, python_source,
                       hashlib.sha256(source_text.encode('utf-8')).digest())
        if fingerprint in seen_sources:
            continue
        seen_sources.add(fingerprint)
        try:
            tree = ast.parse(source_text)
        except (SyntaxError, TypeError, ValueError):
            continue
        caller_locals, statements = local_names_for(tree)
        if declaration and len(tree.body) == 1 and isinstance(tree.body[0], ast.Expr):
            for label in control_labels_in(tree.body[0].value):
                result.setdefault(label, {
                    'kind': 'control-target-declaration',
                    'source': unparse(tree.body[0].value)[:512],
                })
        module_python = (python_source and not (len(tree.body) == 1
                         and isinstance(tree.body[0], ast.FunctionDef)))
        if module_python:
            class PersistentTargets(ast.NodeVisitor):
                def visit_FunctionDef(self, item):
                    pass

                def visit_ClassDef(self, item):
                    pass

                def visit_Lambda(self, item):
                    pass

                def record(self, targets, value):
                    labels = set()
                    if target_data(value):
                        labels.update(control_labels_in(value))
                    if any(expression_path(target) in control_collections for target in targets):
                        labels.update(labels_in(value))
                    for label in labels:
                        result.setdefault(label, {
                            'kind': 'control-target-data',
                            'source': unparse(value)[:512],
                        })

                def visit_Assign(self, item):
                    self.record(item.targets, item.value)
                    self.visit(item.value)

                def visit_AnnAssign(self, item):
                    if item.value is not None:
                        self.record((item.target,), item.value)
                        self.visit(item.value)

            persistent_targets = PersistentTargets()
            for statement in tree.body:
                persistent_targets.visit(statement)
        for call in calls_in(statements):
            if control_call(call):
                for label in labels_in(call.args[0]):
                    result.setdefault(label, {
                        'kind': 'python-control-transfer',
                        'source': unparse(call)[:512],
                    })
                    if len(result) > limit:
                        return {}
                continue
            literal_labels = set(label for argument in list(call.args)
                                 + [keyword.value for keyword in call.keywords
                                    if keyword.arg is not None]
                                 for label in labels_in(argument))
            if not literal_labels:
                continue
            if (isinstance(call.func, ast.Attribute)
                    and call.func.attr in adding_mutators
                    and root_name(call.func.value) not in caller_locals):
                direct_labels = set()
                if expression_path(call.func.value) in control_collections:
                    direct_labels.update(literal_labels)
                for argument in list(call.args) + [keyword.value for keyword in call.keywords
                                                   if keyword.arg is not None]:
                    if target_data(argument):
                        direct_labels.update(control_labels_in(argument))
                for label in direct_labels:
                    result.setdefault(label, {
                        'kind': 'direct-container-mutation',
                        'source': unparse(call)[:512],
                    })
                    if len(result) > limit:
                        return {}
                continue
            function, method = callable_for(call, caller_locals, python_source)
            if function is None:
                continue
            syntax = function_syntax(function, registry.renpy)
            if not isinstance(syntax, ast.FunctionDef):
                continue
            bound = bound_call_arguments(call, syntax, method)
            if bound is None:
                continue
            persistent_parameters, target_parameters = sink_parameters(function, method)
            for parameter in persistent_parameters:
                expression = bound.get(parameter)
                if expression is None:
                    continue
                labels = (labels_in(expression) if parameter in target_parameters
                          else control_labels_in(expression))
                for label in labels:
                    result.setdefault(label, {
                        'kind': 'registration-call',
                        'source': unparse(call)[:512],
                    })
                    if len(result) > limit:
                        return {}
    return result


def forwarded_label_targets(nodes, label_names, limit=4096):
    """Resolve constant calls through labels that forward a parameter to jump.

    A small wrapper label is a common way to validate a destination before a
    ``jump expression``. When the call binds that parameter to an existing
    constant label, the transfer is exact at the call site and must stay
    context-sensitive instead of becoming one union of every caller target.
    """
    from .call_semantics import plan_call

    labels = dict((str(getattr(node, 'name', '') or ''), node) for node in nodes
                  if node_kind(node) == 'Label')
    known_labels = set(str(name) for name in label_names)

    def expression_name(source):
        try:
            expression = ast.parse(str(source or ''), mode='eval').body
        except (SyntaxError, TypeError):
            return None
        return expression.id if isinstance(expression, ast.Name) else None

    def has_label_guard(source, parameter):
        try:
            expression = ast.parse(str(source or ''), mode='eval').body
        except (SyntaxError, TypeError):
            return False
        return (
            isinstance(expression, ast.Call)
            and not expression.keywords
            and len(expression.args) == 1
            and isinstance(expression.func, ast.Attribute)
            and expression.func.attr == 'has_label'
            and isinstance(expression.func.value, ast.Name)
            and expression.func.value.id == 'renpy'
            and isinstance(expression.args[0], ast.Name)
            and expression.args[0].id == parameter
        )

    def parameter_is_mutated(label, parameter):
        pending = list(getattr(label, 'block', None) or ())
        seen = set()
        while pending:
            item = pending.pop()
            if id(item) in seen:
                continue
            seen.add(id(item))
            pending.extend(child for _slot, child in _children(item))
            if node_kind(item) != 'Python':
                continue
            try:
                tree = ast.parse(str(getattr(getattr(item, 'code', None), 'source', '') or ''))
            except (SyntaxError, TypeError):
                return True
            if any(isinstance(candidate, ast.Name) and candidate.id == parameter
                   and isinstance(candidate.ctx, (ast.Store, ast.Del))
                   for candidate in ast.walk(tree)):
                return True
        return False

    def forwarded_parameter(label):
        parameters = set(parameter_names(getattr(label, 'parameters', None)))
        if not parameters:
            return None
        candidates = set()
        linear = True
        for item in (getattr(label, 'block', None) or ()):
            kind = node_kind(item)
            if kind == 'Jump' and linear and getattr(item, 'expression', False):
                name = expression_name(getattr(item, 'target', ''))
                if name in parameters:
                    candidates.add(name)
            elif kind == 'If' and linear:
                for condition, branch in (getattr(item, 'entries', None) or ()):
                    first = (branch or [None])[0]
                    if (node_kind(first) == 'Jump'
                            and getattr(first, 'expression', False)):
                        name = expression_name(getattr(first, 'target', ''))
                        if name in parameters and has_label_guard(condition, name):
                            candidates.add(name)
                linear = False
            elif kind in ('Menu', 'While', 'Return'):
                linear = False
        candidates = [name for name in candidates
                      if not parameter_is_mutated(label, name)]
        return candidates[0] if len(candidates) == 1 else None

    wrappers = {}
    for name, label in labels.items():
        parameter = forwarded_parameter(label)
        if parameter is not None:
            wrappers[name] = (label, parameter)

    result = {}
    for node in nodes:
        if node_kind(node) != 'Call' or getattr(node, 'expression', False):
            continue
        target = str(getattr(node, 'label', '') or '')
        if target.startswith('.'):
            target = str(getattr(node, 'global_label', '') or '') + target
        wrapper = wrappers.get(target)
        if wrapper is None:
            continue
        label, parameter = wrapper
        site = plan_call(getattr(node, 'arguments', None),
                         getattr(label, 'parameters', None))
        if site.reason:
            continue
        binding = next((item for item in site.formal_bindings
                        if item.formal.name == parameter), None)
        expression = binding.expression if binding is not None else None
        destination = (expression.constant_value if expression is not None
                       and expression.constant_known else None)
        if not isinstance(destination, string_types) or destination not in known_labels:
            continue
        result[id(node)] = {
            'target': str(destination), 'wrapper': target,
            'parameter': parameter,
        }
        if len(result) > limit:
            return {}
    return result


def _children(node):
    kind = node_kind(node)
    if kind in ("Label", "While", "Translate"):
        return [("block", child) for child in (getattr(node, "block", None) or [])]
    if kind == "If":
        result = []
        for index, (_condition, block) in enumerate(getattr(node, "entries", None) or []):
            result.extend(("if:%d" % index, child) for child in (block or []))
        return result
    if kind == "Menu":
        result = []
        for index, item in enumerate(getattr(node, "items", None) or []):
            if item and len(item) >= 3:
                result.extend(("menu:%d" % index, child) for child in (item[2] or []))
        return result
    if kind == 'UserStatement':
        result = [('code', child) for child in (getattr(node, 'code_block', None) or ())]
        for index, subparse in enumerate(getattr(node, 'subparses', ())):
            result.extend(('subparse:%d' % index, child) for child in subparse.block)
        return result
    return []


def _content_text(value):
    """Normalize source text without erasing semantically meaningful spaces."""
    return text_value(value or "").replace("\r\n", "\n").replace("\r", "\n")


def _content_value(node):
    kind = node_kind(node)
    result = {"kind": kind}
    if kind == "Python":
        result["source"] = _content_text(getattr(getattr(node, "code", None), "source", ""))
    elif kind in ("Say", "TranslateSay"):
        result.update({"who": _content_text(getattr(node, "who", "") or ""),
                       "what": _content_text(getattr(node, "what", "") or "")})
    elif kind == "UserStatement":
        result["line"] = _content_text(getattr(node, "line", "") or "")
    elif kind in ("Jump", "Call"):
        result.update({"target": _content_text(getattr(node, "target" if kind == "Jump" else "label", "") or ""),
                       "expression": bool(getattr(node, "expression", False))})
        if kind == "Call":
            arguments = getattr(node, "arguments", None)
            result["arguments"] = [
                [str(key) if key is not None else None, _content_text(source)]
                for key, source in (getattr(arguments, "arguments", None) or [])
            ]
    elif kind == "Return":
        result["expression"] = _content_text(getattr(node, "expression", "") or "")
    elif kind == "If":
        result["conditions"] = [_content_text(condition) for condition, _block in (getattr(node, "entries", None) or [])]
    elif kind == "While":
        result["condition"] = _content_text(getattr(node, "condition", "True"))
    elif kind == "Menu":
        result["set"] = _content_text(getattr(node, "set", "") or "")
        from .menu_semantics import argument_sources
        result['arguments'] = argument_sources(getattr(node, 'arguments', None))
        result['item_arguments'] = [argument_sources(item) for item in (getattr(node, 'item_arguments', None) or ())]
        result["items"] = [
            [_content_text(item[0] if len(item) > 0 else ""),
             _content_text(item[1] if len(item) > 1 else "")]
            for item in (getattr(node, "items", None) or []) if item
        ]
    elif kind == "Label":
        result["name"] = _content_text(getattr(node, "name", "") or "")
        result["parameters"] = parameter_names(getattr(node, "parameters", None))
    return result


def parsed_statement(renpy, node):
    """Older ASTs defer parsing user statements until first use."""
    parsed = getattr(node, 'parsed', None)
    if parsed is None:
        parser = getattr(getattr(renpy, 'statements', None), 'parse', None)
        if parser is not None:
            parsed = parser(node, node.line, node.block)
            node.parsed = parsed
    return parsed


def statement_handler(renpy, method, parsed):
    """Read a registered handler across Ren'Py statement API versions."""
    statements = getattr(renpy, 'statements', None)
    if statements is None:
        return None
    getter = getattr(statements, 'get', None)
    if getter is not None:
        return getter(method, parsed)
    return statements.registry.get(parsed[0], {}).get(method)


def prediction_statement(renpy, node):
    """Read lazy built-in statements on old engines without caching on the node."""
    parsed = getattr(node, 'parsed', None)
    if parsed:
        return parsed
    registry = getattr(getattr(renpy, 'statements', None), 'registry', {})
    line = getattr(node, 'line', '')
    words = tuple(line.split())
    if not words or getattr(node, 'block', None):
        return None
    # A longer registered keyword can end directly before punctuation, e.g. choose().
    tokens = tuple(re.findall(r'\w+|\S', line, re.UNICODE))
    candidates = [name for name in registry if name and
                  (words[:len(name)] == name or tokens[:len(name)] == name)]
    name = max(candidates, key=len) if candidates else ()
    if name in (('window', 'show'), ('window', 'hide'), ('window', 'auto')):
        origin = 'renpy/common/000window.rpy'
    elif name == ('voice',):
        origin = 'renpy/common/00voice.rpy'
    elif name in (('pause',), ('play',), ('queue',), ('stop',), ('play', 'music'), ('play', 'sound'),
                  ('queue', 'music'), ('queue', 'sound'), ('stop', 'music'), ('stop', 'sound')):
        origin = 'renpy/common/000statements.rpy'
    else:
        return None
    registration = registry[name]
    if registration.get('next') is not None:
        return None
    for method in ('parse', 'execute'):
        handler = registration.get(method)
        code = getattr(handler, '__code__', getattr(handler, 'func_code', None))
        filename = getattr(code, 'co_filename', '').replace('\\', '/')
        if filename != origin and not filename.endswith('/' + origin):
            return None
    return renpy.statements.parse(node, line, node.block)


def presentation_statement(renpy, node):
    """Recognize standard handlers by their engine source, including overrides."""
    parsed = parsed_statement(renpy, node)
    if not isinstance(parsed, (tuple, list)) or not parsed:
        return False
    name = tuple(parsed[0]) if not isinstance(parsed[0], string_types) else tuple(parsed[0].split())
    audio = name in (('play',), ('queue',), ('stop',), ('pause',), ('voice',),
                    ('play', 'music'), ('play', 'sound'), ('queue', 'music'), ('queue', 'sound'),
                    ('stop', 'music'), ('stop', 'sound'))
    window = name in (('window', 'show'), ('window', 'hide'), ('window', 'auto'))
    nvl = name in (('nvl', 'clear'), ('nvl', 'show'), ('nvl', 'hide'))
    if not audio and not window and not nvl:
        return False
    handler = statement_handler(renpy, 'execute', parsed)
    code = getattr(handler, '__code__', getattr(handler, 'func_code', None))
    filename = getattr(code, 'co_filename', '').replace('\\', '/')
    return filename.endswith(('renpy/common/00nvl_mode.rpy',) if nvl else ('renpy/common/000window.rpy',) if window else
                             ('renpy/common/000statements.rpy', 'renpy/common/00voice.rpy'))


class IdentityIndex(object):
    """Map live Ren'Py nodes to deterministic structural references."""

    def __init__(self, graph_id="", nodes=(), gamedir=""):
        self.graph_id = graph_id or ""
        self.gamedir = gamedir or ""
        self.refs = {}
        self.paths = {}
        self.aliases = {}
        self.scopes = {}
        self.fallback_nodes = []
        self.ambiguous_nodes = []
        self._build(list(nodes or ()))

    def _build(self, nodes):
        assigned = set()
        used_paths = {}

        def walk(node, path, scope=None):
            if node is None or id(node) in assigned:
                return
            occurrence = used_paths.get(path, 0)
            used_paths[path] = occurrence + 1
            if occurrence:
                path = "%s~%d" % (path, occurrence)
            assigned.add(id(node))
            self.paths[id(node)] = path
            self.scopes[id(node)] = scope
            children = _children(node)
            counts = {}
            for role, child in children:
                kind = node_kind(child)
                count_key = (role, kind)
                ordinal = counts.get(count_key, 0)
                counts[count_key] = ordinal + 1
                child_scope = scope
                if node_kind(node) == "Label":
                    child_scope = (set(parameter_names(getattr(node, "parameters", None))), node)
                walk(child, "%s/%s/%s:%d" % (path, role, kind, ordinal), child_scope)

        roots = [node for node in nodes if node_kind(node) in ("Label", "Translate")]
        roots.sort(key=lambda node: (
            0 if node_kind(node) == "Translate" else 1,
            str(getattr(node, "name", "") or getattr(node, "identifier", "")),
            str(getattr(node, "language", "")), node_source_path(node, self.gamedir),
            int(getattr(node, "linenumber", 0) or 0),
        ))
        for node in roots:
            if node_kind(node) == "Label":
                walk(node, "label:%s" % str(getattr(node, "name", "")),
                     (set(parameter_names(getattr(node, "parameters", None))), node))
            else:
                owner = str(getattr(node, "identifier", "") or getattr(node, "name", ""))
                language = str(getattr(node, "language", "") or "default")
                walk(node, "translation:%s:%s" % (owner, language), None)

        remaining = [node for node in nodes if id(node) not in assigned]
        remaining.sort(key=lambda node: (
            node_source_path(node, self.gamedir), node_kind(node),
            int(getattr(node, "linenumber", 0) or 0),
        ))
        root_counts = {}
        fallback_keys = {}
        for node in remaining:
            key = (node_source_path(node, self.gamedir), node_kind(node),
                   int(getattr(node, "linenumber", 0) or 0))
            ordinal = root_counts.get(key, 0)
            root_counts[key] = ordinal + 1
            fallback_keys.setdefault(key, []).append(id(node))
            self.fallback_nodes.append(id(node))
            walk(node, "file:%s/%s/line:%d/occurrence:%d" %
                 (key[0], key[1], key[2], ordinal), None)
        for values in fallback_keys.values():
            if len(values) > 1:
                self.ambiguous_nodes.extend(values)

        for node in nodes:
            path = self.paths.get(id(node), "file:%s/%s:0" % (node_source_path(node, self.gamedir), node_kind(node)))
            structural_id = stable_digest({"version": 1, "path": path, "kind": node_kind(node)}, "S_")
            node_id = "N_" + structural_id[2:]
            content_hash = stable_digest(_content_value(node), "C_", 64)
            ref = NodeRef(self.graph_id, node_id, structural_id, content_hash)
            self.refs[id(node)] = ref
            filename = str(getattr(node, "filename", "") or "")
            source_path = node_source_path(node, self.gamedir)
            line = str(getattr(node, "linenumber", "") or "")
            aliases = [str(getattr(node, "name", "") or "")]
            if filename or line:
                aliases.append("%s:%s" % (filename, line))
            if source_path or line:
                aliases.extend(("%s:%s" % (source_path, line),
                                "%s:%s" % ("game/" + source_path, line)))
            for alias in aliases:
                if alias and alias not in self.aliases:
                    self.aliases[alias] = ref

    def ref_for(self, node):
        return self.refs.get(id(node))

    def scope_for(self, node):
        """Return formal names and the owning label structural ID."""
        scope = self.scopes.get(id(node))
        if not scope:
            return (), ""
        names, label = scope
        owner = self.ref_for(label)
        return tuple(sorted(names)), owner.structural_id if owner is not None else ""

    def resolve(self, value):
        if value is None:
            return None
        text = str(value)
        for ref in self.refs.values():
            if ref.node_id == text or ref.structural_id == text:
                return ref
        return self.aliases.get(text)

    def edge_id(self, source, target, kind, slot=""):
        source_ref = self.ref_for(source) if not isinstance(source, string_types) else None
        target_ref = self.ref_for(target) if target is not None and not isinstance(target, string_types) else None
        source_id = source_ref.structural_id if source_ref else text_value(source or "")
        target_id = target_ref.structural_id if target_ref else (text_value(target or "") if target is not None else "")
        # Callers use both AST integer indexes and serialized string slots;
        # normalize them before hashing so Hook, GraphMachine, and StoryGraph
        # derive the same reference.
        slot = "" if slot is None else text_value(slot)
        return stable_digest({"version": 1, "from": source_id, "to": target_id,
                             "kind": kind, "slot": slot}, "E_")


def script_manifest(gamedir, source_paths=None, nodes=()):
    """Return source identity; optionally collect physical .rpy paths for reuse."""
    candidates = {}
    excluded_directory_names = set((
        "cache", "saves", "save", "tmp", "temp", ".renpy", "__pycache__",
    ))
    for root, _dirs, files in os.walk(gamedir or ""):
        _dirs[:] = [
            name for name in _dirs
            if name.lower() not in excluded_directory_names
            and not name.lower().startswith(("zz_renpylens_", ".renpylens-"))
        ]
        for filename in files:
            lowered = filename.lower()
            if not lowered.endswith((".rpy", ".rpyc", ".rpym", ".rpymc", ".rpa", ".rpi")):
                continue
            relative = os.path.relpath(os.path.join(root, filename), gamedir).replace("\\", "/")
            path_parts = [part.lower() for part in relative.split("/")]
            if lowered.startswith(("zz_renpylens_", "_translator_hook")):
                continue
            if lowered == "_renpylens_semantics.zip":
                continue
            if any(part in excluded_directory_names for part in path_parts[:-1]):
                continue
            if any(part.startswith(("zz_renpylens_", ".renpylens-")) for part in path_parts):
                continue
            logical = canonical_path(relative)
            if logical in candidates and lowered.endswith(".rpyc"):
                continue
            try:
                digest = hashlib.sha256()
                with open(os.path.join(root, filename), "rb") as stream:
                    while True:
                        chunk = stream.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                candidates[logical] = {"path": logical, "size": os.path.getsize(os.path.join(root, filename)),
                                       "sha256": digest.hexdigest()}
                if source_paths is not None and lowered.endswith('.rpy'):
                    source_paths.append(os.path.join(root, filename))
            except (OSError, IOError):
                continue
    files = sorted(candidates.values(), key=lambda item: (item["path"].lower(), item["path"]))
    identity = files
    if not files and nodes:
        statements = []
        for node in nodes:
            path = node_source_path(node, gamedir)
            if path.lower().startswith('renpy/common/') or 'zz_renpylens_' in path.lower():
                continue
            statements.append((path, node_kind(node), int(getattr(node, 'linenumber', 0) or 0),
                               stable_digest(_content_value(node), 'C_', 64)))
        if statements:
            identity = {'script_files': [], 'ast_statements': sorted(statements)}
    graph_id = stable_digest(identity, "G_", 64)
    return {"sha256": graph_id[2:], "script_files": files}, graph_id


def graph_id_for(gamedir):
    return script_manifest(gamedir)[1]


def runtime_script_id(identity, nodes):
    """Fingerprint loaded scripts even when the project stores them inside RPA."""
    statements = []
    for node in nodes:
        path = node_source_path(node, identity.gamedir).lower()
        if path.startswith('renpy/common/') or 'zz_renpylens_' in path:
            continue
        ref = identity.ref_for(node)
        statements.append((ref.node_id, ref.content_hash))
    archives = []
    for root, _dirs, files in os.walk(identity.gamedir):
        for name in files:
            if name.lower().endswith('.rpa'):
                path = os.path.join(root, name)
                attributes = os.stat(path)
                archives.append((canonical_path(os.path.relpath(path, identity.gamedir)),
                                 attributes.st_size, attributes.st_mtime))
    return stable_digest((identity.graph_id, sorted(statements), sorted(archives)), 'RS_', 64)


def initial_scalar_state(nodes, store=None):
    """Read declarations and the already initialized scalar store.

    Ren'Py has completed initialization before export. Reading its module
    dictionary also covers literal globals declared in init Python blocks.
    No expression or user callable is evaluated by this adapter.
    """
    from .static_values import constant_value
    values, ambiguous = {}, set()
    for node in nodes:
        if type(node).__name__ not in ("Define", "Default") or getattr(node, "store", "store") != "store":
            continue
        name = getattr(node, "varname", "")
        value, known = constant_value(getattr(getattr(node, "code", None), "source", ""))
        if not name or not known or type(value) not in (bool, int, float, str, type(None)):
            continue
        if name in values and values[name] != value:
            ambiguous.add(name)
        values[name] = value
    result = dict((name, value) for name, value in values.items() if name not in ambiguous)
    if store is not None:
        result.update((name, value) for name, value in vars(store).items()
                      if not name.startswith('_') and type(value) in (bool, int, float, str, type(None)))
    return result


def screen_source_records(renpy, selected_names=None):
    """Extract adapter-neutral action records from registered SL AST objects.

    Ren'Py 7.x and 8.x expose slightly different registry and AST shapes, so
    this deliberately uses data attributes only.  It never invokes screen
    functions, Action constructors, or user callables.
    """
    # Keep clicked aliases and offline control grouping out of the public
    # live-screen records.
    return _screen_source_records(renpy, selected_names, clicked_buttons=())


def _hover_writes(source):
    """Inspect action sequences only. Arguments of unrelated calls are not actions."""
    from .static_values import constant_value
    try:
        pending = [ast.parse(source, mode='eval').body]
    except (SyntaxError, TypeError, ValueError):
        return
    for call in pending:
        if isinstance(call, (ast.List, ast.Tuple)):
            pending.extend(call.elts)
        elif (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
              and call.func.id in ('SetVariable', 'SetScreenVariable', 'SetLocalVariable')
              and len(call.args) == 2 and not call.keywords):
            key, known = constant_value(unparse(call.args[0]))
            value, closed = constant_value(unparse(call.args[1]))
            if known and isinstance(key, string_types) and closed:
                yield key, value


def _pair_screen_captions(actions, texts, sites, unowned, conditional):
    """Match within compatible SL branches. Keep all ownership data out of the IR."""
    from collections import defaultdict
    from .static_values import constant_value
    buttons, hovered, groups = defaultdict(list), defaultdict(list), defaultdict(set)
    cleared = defaultdict(dict)
    for action in actions:
        if action['attribute'] == 'unhovered' and 'control_index' in action:
            cleared[action['control_index']].update(_hover_writes(action['source']))
    for action in actions:
        index = action.get('control_index')
        if index is None:
            continue
        active, known = constant_value(action['guard'] or 'True')
        if known and not active:
            continue
        path, branches = sites[id(action)]
        if action['attribute'] == 'hovered':
            for key, value in _hover_writes(action['source']):
                if value or key in cleared[index] and value != cleared[index][key]:
                    hovered[key].append((index, branches))
        elif action['attribute'] == 'action':
            buttons[index].append(action)
            for group in path:
                groups[group].add(index)

    def compatible(left, right):
        return all(right.get(key, value) == value for key, value in left.items())

    matches = defaultdict(list)
    for entry, path, branches, reads in unowned:
        owners = set()
        for key in reads.intersection(hovered):
            writers = [(i, scope) for i, scope in hovered[key] if compatible(branches, scope)]
            exact = {i for i, scope in writers if scope == branches}
            owners.update(exact or {i for i, scope in writers})
        if not owners:
            for group in reversed(path):
                if groups[group]:
                    owners = groups[group]
                    break
            priority = 1
        else:
            priority = 0
        if len(owners) == 1:
            matches[next(iter(owners))].append((priority, entry, branches))

    used = set()
    for index, records in buttons.items():
        for action in records:
            if action['texts']:
                continue
            scope = sites[id(action)][1]
            candidates = [(rank, entry) for rank, entry, branches in matches[index]
                          if compatible(scope, branches) and entry['loops'] == action.get('loops', [])]
            # An explicit hover link identifies the visible title even when
            # the conditional accessibility description has different wording.
            if not any(rank == 0 for rank, entry in candidates) and id(action) in conditional:
                action['texts'] = conditional[id(action)]
                continue
            if candidates:
                best = min(rank for rank, entry in candidates)
                for rank, entry in candidates:
                    if rank == best:
                        action['texts'].append({'source': entry['source'], 'guard': entry['guard']})
                        used.add(id(entry))
    texts[:] = [entry for entry in texts if id(entry) not in used]


def _screen_source_records(renpy, selected_names=None,
                           clicked_buttons=('hotspot', 'button', 'imagebutton', 'textbutton')):
    display = getattr(renpy, "display", None)
    screen_module = getattr(display, "screen", None)
    registry = getattr(screen_module, "screens", None)
    if registry is None:
        registry = getattr(screen_module, "screens_by_name", None)
    if not hasattr(registry, "items"):
        return []

    def source_text(value):
        if isinstance(value, string_types):
            return value
        for attr in ("source", "code", "expression"):
            candidate = getattr(value, attr, None)
            if isinstance(candidate, string_types):
                return candidate
        return ""

    def children(value):
        result = []
        for attr in ("children", "block"):
            items = getattr(value, attr, None)
            if isinstance(items, (list, tuple)):
                result.extend(items)
            elif type(items).__name__ == 'SLBlock':
                result.append(items)
        return result

    def branch_guards(value, guard):
        earlier = []
        for condition, body in getattr(value, "entries", ()) or ():
            condition = source_text(condition)
            terms = ([guard] if guard else []) + ["not (%s)" % item for item in earlier]
            if condition:
                terms.append(condition)
                earlier.append(condition)
            yield body, " and ".join("(%s)" % term for term in terms)

    def captions(value, guard="", nested=False):
        result = []
        displayable = getattr(value, "displayable", None)
        if nested and getattr(displayable, '__name__', '').lower().lstrip('_') in clicked_buttons:
            return result
        if getattr(displayable, "__name__", "").lower().lstrip('_') in ("text", "textbutton"):
            positional = getattr(value, "positional", ()) or ()
            if positional:
                result.append({"source": source_text(positional[0]), "guard": guard})
        for child in children(value):
            result.extend(captions(child, guard, True))
        for body, condition in branch_guards(value, guard):
            result.extend(captions(body, condition, True))
        return result

    def properties_of(value):
        properties = dict(getattr(value, 'keyword', ()) or ())
        keyword_values = getattr(value, 'keywords', None)
        if isinstance(keyword_values, dict):
            properties.update(keyword_values)
        return properties

    def property_blocks(owner, guard):
        for child in children(owner):
            if type(child).__name__ in ('SLIf', 'SLShowIf', 'SLBlock'):
                yield child, guard
                for pair in property_blocks(child, guard):
                    yield pair
        for body, condition in branch_guards(owner, guard):
            if type(body).__name__ == 'SLBlock':
                yield body, condition
                for pair in property_blocks(body, condition):
                    yield pair

    def text_reads(value, guard):
        reads = set()
        for block, condition in [(value, guard)] + list(property_blocks(value, guard)):
            for expr in [condition] + list(properties_of(block).values()):
                try:
                    tree = ast.parse(source_text(expr) or 'True', mode='eval')
                except (SyntaxError, TypeError, ValueError):
                    continue
                reads.update(part.id for part in ast.walk(tree)
                             if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Load))
        return reads

    def add_action(value, source, attribute, guard, actions, loops, bindings, control):
        owner = control[0] if control else value
        record = {"source": source, "attribute": "action" if attribute == "clicked" else attribute, "guard": guard,
                  "texts": captions(owner, guard)}
        if bindings:
            record['locals'] = dict(bindings)
        displayable = getattr(owner, 'displayable', None)
        display_kind = getattr(displayable, '__name__', '').lower().lstrip('_')
        record['interaction'] = 'automatic' if display_kind in ('timer', 'onevent') else 'button'
        if control:
            record['control_index'] = control[1]
            properties = control[2]
        else:
            properties = properties_of(value)
        record['button'] = {'kind': display_kind, 'properties': dict(
            (key, source_text(properties[key])) for key in
            ('alt', 'tooltip', 'xalign', 'yalign', 'xpos', 'ypos', 'pos', 'align', 'idle', 'auto') if key in properties)}
        if display_kind == 'hotspot':
            record['button']['area'] = [source_text(item) for item in getattr(owner, 'positional', ()) or ()]
        for key in ('alt', 'tooltip'):
            if key in properties and not record['texts']:
                record['texts'] = [{'source': source_text(properties[key]), 'guard': guard}]
        if 'sensitive' in properties:
            record['guard'] = '(%s) and (%s)' % (guard or 'True', source_text(properties['sensitive']))
        if getattr(displayable, '__name__', '').lower() == 'onevent':
            positional = getattr(value, 'positional', ()) or ()
            if positional:
                from .static_values import constant_value
                event, known = constant_value(source_text(positional[0]))
                record['event'] = event if known else 'dynamic'
        if loops:
            record["loops"] = list(loops)
        location = getattr(value, "location", ()) or ()
        if location:
            record["location"] = {"path": canonical_path(location[0], getattr(renpy.config, "gamedir", "")),
                                  "line": location[1] if len(location) > 1 else None}
        if record not in actions:
            actions.append(record)
            if attribute in ('action', 'clicked') and not record['texts']:
                variants = []
                for block, condition in property_blocks(owner, guard):
                    props = properties_of(block)
                    for key in ('alt', 'tooltip'):
                        if key in props:
                            variants.append({'source': source_text(props[key]), 'guard': condition})
                            break
                if variants:
                    if control:
                        conditional[id(record)] = variants
                    else:
                        record['texts'] = variants

    def branch_terms(guard):
        # Separate SLIf nodes can test the same condition. Compare syntax,
        # including negated earlier arms, independently of node identity.
        if not guard:
            return {}
        try:
            pending = [ast.parse(guard, mode='eval').body]
        except (SyntaxError, ValueError, TypeError):
            return {guard: True}
        terms = {}
        for part in pending:
            if isinstance(part, ast.BoolOp) and isinstance(part.op, ast.And):
                pending.extend(part.values)
            elif isinstance(part, ast.UnaryOp) and isinstance(part.op, ast.Not):
                terms[ast.dump(part.operand)] = False
            else:
                terms[ast.dump(part)] = True
        return terms

    def walk(value, actions, uses, seen, guard="", loops=(), texts=None, bindings=None, continues=None,
             control=None, path=(), inside_button=False):
        if value is None or id(value) in seen:
            return dict(bindings or {})
        seen.add(id(value))
        kind = type(value).__name__
        bindings = dict(bindings or {})
        if kind == 'SLContinue' and continues is not None:
            continues.append(guard or 'True')
            return bindings
        if kind == 'SLPython':
            code = source_text(getattr(value, 'code', None))
            python.append({'source': code, 'guard': guard, 'loops': list(loops), 'locals': dict(bindings)})
            try:
                for statement in ast.parse(code).body:
                    if isinstance(statement, ast.Assign):
                        for target in statement.targets:
                            if isinstance(target, ast.Name):
                                bindings[target.id] = unparse(statement.value)
                    elif isinstance(statement, (ast.AugAssign, ast.Delete)):
                        targets = statement.targets if isinstance(statement, ast.Delete) else (statement.target,)
                        for target in targets:
                            if isinstance(target, ast.Name):
                                bindings.pop(target.id, None)
            except SyntaxError:
                pass
        if kind not in ('SLScreen', 'SLBlock', 'SLDisplayable', 'SLIf', 'SLShowIf', 'SLFor',
                        'SLPython', 'SLUse', 'SLTransclude', 'SLDefault', 'SLPass'):
            inspection_unknown.append(kind)

        def add_expression(expression):
            text = source_text(expression)
            if not text:
                return
            try:
                tree = ast.parse(text, mode='eval')
            except SyntaxError:
                inspection_unknown.append('expression')
                return
            if any(isinstance(item, ast.Call) for item in ast.walk(tree)):
                expressions.append({'source': text, 'guard': guard, 'loops': list(loops), 'locals': dict(bindings)})

        if kind == 'SLDefault':
            defaults.append({'name': str(getattr(value, 'variable', '') or ''),
                             'source': source_text(getattr(value, 'expression', None)), 'guard': guard})
            add_expression(getattr(value, 'expression', None))
        lowered_target = None
        if type(value).__name__ == "SLFor":
            continues = []
            variable = source_text(getattr(value, "variable", ""))
            # Ren'Py lowers tuple loop targets into a temporary plus an
            # initial unpacking assignment. Recover that declared target.
            nested = children(value)
            if nested and type(nested[0]).__name__ == "SLPython":
                code = source_text(getattr(nested[0], "code", None))
                body = ast.parse(code).body
                if len(body) == 1 and isinstance(body[0], ast.Assign) and isinstance(body[0].value, ast.Name) and body[0].value.id == variable:
                    variable = unparse(body[0].targets[0])
                    lowered_target = nested[0]
            loops = loops + ({"variable": variable,
                              "expression": source_text(getattr(value, "expression", ""))},)
        displayable = getattr(value, "displayable", None)
        positional = getattr(value, "positional", ()) or ()
        display_kind = getattr(displayable, '__name__', '').lower().lstrip('_')
        if clicked_buttons:
            if display_kind in ('frame', 'vbox', 'hbox', 'fixed'):
                path = path + (id(value),)
            # In screen language an if/else inside one button puts the
            # keywords on child blocks. Preserve the owning displayable
            # across those blocks only, never across another widget.
            if display_kind in clicked_buttons:
                control = (value, len(seen), properties_of(value))
                inside_button = True
            elif control and kind in ('SLIf', 'SLShowIf', 'SLBlock') and not displayable:
                props = control[2].copy()
                props.update(properties_of(value))
                control = (control[0], control[1], props)
            else:
                control = None
        if display_kind == 'input':
            properties = properties_of(value)
            if 'value' in properties:
                inputs.append({'source': source_text(properties['value']), 'guard': guard,
                               'loops': list(loops), 'locals': dict(bindings)})
        for expression in positional:
            add_expression(expression)
        if kind == 'SLFor':
            add_expression(getattr(value, 'expression', None))
        if texts is not None and positional and getattr(displayable, "__name__", "").lower().lstrip('_') in ("text", "textbutton"):
            location = getattr(value, "location", ()) or ()
            texts.append({"source": source_text(positional[0]), "guard": guard,
                          "loops": list(loops), "location": {
                              "path": canonical_path(location[0], getattr(renpy.config, "gamedir", "")) if location else "",
                              "line": location[1] if len(location) > 1 else None}})
            if clicked_buttons and display_kind == 'text' and not inside_button:
                unowned.append((texts[-1], path, branch_terms(guard), text_reads(value, guard)))
        first_action = len(actions)
        attrs = ("action", "alternate", "hovered", "unhovered")
        keywords = getattr(value, "keywords", None)
        keyword_list = getattr(value, "keyword", None)
        if control:
            explicit = (source_text(getattr(value, 'action', None))
                        or hasattr(keywords, 'items') and 'action' in keywords
                        or isinstance(keyword_list, (list, tuple)) and any(
                            isinstance(pair, (list, tuple)) and pair and pair[0] == 'action' for pair in keyword_list))
            if not explicit:
                attrs += ("clicked",)
        for attr in attrs:
            text = source_text(getattr(value, attr, None))
            if text:
                add_action(value, text, attr, guard, actions, loops, bindings, control)
        if hasattr(keywords, "items"):
            for key, item in keywords.items():
                if str(key) in attrs:
                    text = source_text(item)
                    if text:
                        add_action(value, text, str(key), guard, actions, loops, bindings, control)
                else:
                    add_expression(item)
        if isinstance(keyword_list, (list, tuple)):
            for entry in keyword_list:
                if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                    continue
                key, item = entry[0], entry[1]
                if str(key) in attrs:
                    text = source_text(item)
                    if text:
                        add_action(value, text, str(key), guard, actions, loops, bindings, control)
                else:
                    add_expression(item)
        if control:
            for action in actions[first_action:]:
                sites[id(action)] = (path, branch_terms(guard))
        if type(value).__name__.lower().endswith("use"):
            used = getattr(value, "target", None) or getattr(value, "screen", None)
            if isinstance(used, string_types):
                argument_info = getattr(value, 'args', None) or getattr(value, 'arguments', None)
                from .call_semantics import argument_entries
                arguments = argument_entries(argument_info)
                if arguments or guard or loops or bindings:
                    uses.append({'name': used, 'arguments': [[argument.keyword, argument.expression.source, argument.unpacking] for argument in arguments],
                                 'guard': guard, 'loops': list(loops), 'locals': dict(bindings)})
                else:
                    uses.append(used)
            else:
                uses.append({"dynamic": source_text(used) or str(used or "")})
        entries = getattr(value, "entries", None)
        if isinstance(entries, (list, tuple)):
            earlier = []
            for entry in entries:
                if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                    continue
                condition = source_text(entry[0]) if entry[0] is not None else ""
                add_expression(condition)
                exclusions = " and ".join("not (%s)" % item for item in earlier)
                branch_guard = condition
                if exclusions and condition:
                    branch_guard = "(%s) and (%s)" % (exclusions, condition)
                elif exclusions:
                    branch_guard = exclusions
                if guard and branch_guard:
                    branch_guard = "(%s) and (%s)" % (guard, branch_guard)
                elif guard:
                    branch_guard = guard
                branch_path = path + (id(entry[1]),) if condition or earlier else path
                walk(entry[1], actions, uses, seen, branch_guard, loops, texts, bindings, continues, control,
                     branch_path, inside_button)
                if condition:
                    earlier.append(condition)
        child_bindings = dict(bindings)
        for child in children(value):
            if child is lowered_target:
                continue
            child_guard = guard
            if continues:
                child_guard = '(%s) and (%s)' % (guard or 'True', ' and '.join('not (%s)' % item for item in continues))
            updated = walk(child, actions, uses, seen, child_guard, loops, texts, child_bindings, continues,
                           control, path, inside_button)
            if type(child).__name__ == 'SLPython':
                child_bindings = updated
        return bindings

    records = []
    for key, registered in registry.items():
        name = key[0] if isinstance(key, tuple) and key else key
        if selected_names is not None and name not in selected_names:
            continue
        variant = key[1] if isinstance(key, tuple) and len(key) > 1 else ""
        ast_root = (getattr(registered, "ast", None)
                    or getattr(registered, "screen", None)
                    or getattr(registered, "sl_screen", None))
        if ast_root is None:
            continue
        actions = []
        uses = []
        texts = []
        python, expressions, inspection_unknown, defaults, inputs = [], [], [], [], []
        sites, unowned, conditional = {}, [], {}
        walk(ast_root, actions, uses, set(), texts=texts)
        if clicked_buttons and (unowned or conditional):
            _pair_screen_captions(actions, texts, sites, unowned, conditional)
        parameter_info = getattr(ast_root, "parameters", None) or getattr(registered, "parameters", None)
        values = getattr(parameter_info, "parameters", None)
        if isinstance(values, dict):
            values = list(values.values())
            if all(getattr(item, "position", None) is not None for item in values): values.sort(key=lambda item: item.position)
            declarations = [(item.name, None if item.default is item.empty else item.default, int(item.kind)) for item in values]
        else:
            declarations = [(parameter_name, default, 1) for parameter_name, default in
                            (values or getattr(parameter_info, "positional", ()) or ())]
            for attr, kind in (("extrapos", 2), ("extrakw", 4)):
                if getattr(parameter_info, attr, None): declarations.append((getattr(parameter_info, attr), None, kind))
        parameters = [item[0] for item in declarations] or parameter_names(parameter_info)
        location = getattr(ast_root, "location", None) or getattr(ast_root, "loc", None)
        location_path = getattr(ast_root, "filename", "")
        location_line = getattr(ast_root, "linenumber", None)
        if isinstance(location, (list, tuple)):
            if len(location) > 0:
                location_path = location[0]
            if len(location) > 1:
                location_line = location[1]
        records.append({
            "name": str(name or ""), "variant": str(variant or ""),
            "modal": str(getattr(registered, 'modal', 'False')),
            "zorder": str(getattr(registered, 'zorder', '0')),
            "tag": getattr(ast_root, 'tag', None) or getattr(registered, 'tag', None) or str(name or ''),
            "parameters": list(parameters or ()), "actions": actions, "uses": uses, "texts": texts,
            "python": python, "expressions": expressions, "inspection_unknown": sorted(set(inspection_unknown)),
            "defaults": defaults,
            "inputs": inputs,
            "parameter_declarations": [[name, str(default) if default is not None else None, kind] for name, default, kind in declarations],
            "location": {
                "path": canonical_path(location_path,
                                       getattr(getattr(renpy, "config", None), "gamedir", "")),
                "line": location_line, "column": None,
            },
        })
    return sorted(records, key=lambda item: (item["name"], item["variant"]))
