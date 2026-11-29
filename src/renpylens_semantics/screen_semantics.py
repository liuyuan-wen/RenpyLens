"""Static Screen Language semantics and source-scan fallback evidence.

This module never evaluates Screen Python or calls Action constructors.  It
only inspects parsed syntax/data and converts recognized native actions into
typed IR.  The source scanner remains available for candidate evidence.
"""

import ast
from .runtime_compat import unparse, python_source
import io
import os
import re

from .expressions import parse_expression_ir
from .model import (EffectIR, PrecisionSet, ScreenActionIR,
                    SourceLocation, SymbolRef, stable_digest)


def _source(node, original=""):
    if original:
        segment = getattr(ast, "get_source_segment", lambda *_args: None)(original, node)
        if segment:
            return segment
    try:
        return unparse(node)
    except Exception:
        if isinstance(node, ast.Str):
            return repr(node.s)
        if isinstance(node, ast.Name):
            return node.id
        if hasattr(ast, "Num") and isinstance(node, ast.Num):
            return repr(node.n)
        return ""


def _literal_string(node):
    if isinstance(node, ast.Str):
        return node.s
    if hasattr(ast, "Constant") and isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _symbol_from_name(name, local_names=(), local_owner=""):
    name = str(name or "")
    if name.startswith("persistent."):
        return SymbolRef.persistent(name.split(".", 1)[1])
    if name.startswith("store."):
        return SymbolRef.store(name.split(".", 1)[1])
    if name in set(local_names or ()):
        return SymbolRef.local(name, local_owner)
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        return SymbolRef.store(name)
    return SymbolRef.unknown(name or "*", "unknown")


def _action_id(screen_id, path, source):
    return stable_digest({"screen": screen_id, "path": list(path), "source": source}, "A_")


def _wrapper_argument(node):
    if len(node.args) == 1 and not node.keywords:
        return node.args[0]
    if not node.args and len(node.keywords) == 1 and node.keywords[0].arg == 'expression':
        return node.keywords[0].value
    return None


def _wrapper_scalar(node, registry, local_names=(), call_resolver=None):
    from .static_values import constant_value
    value, known = constant_value(_source(node))
    if known and not any(isinstance(item, ast.Call) for item in ast.walk(node)):
        return not isinstance(value, (list, tuple))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return True
    if registry:
        from .data_types import data_shape, SCALARS
        shape = (call_resolver.shape(node, local_names) if hasattr(call_resolver, 'shape')
                 else data_shape(registry, node, local_names))
        return bool(shape and (shape['type'] in SCALARS or
                    shape['type'] == 'container' and shape.get('container_kind') == 'dict'))
    return False


def _conditional_action(node, registry):
    if isinstance(node, ast.IfExp):
        return node.test, node.body, node.orelse
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'If'
            and (not registry or registry.native_action('If'))):
        keywords = {item.arg: item.value for item in node.keywords}
        test = node.args[0] if node.args else keywords.get('expression')
        if test is not None:
            return (test,
                    node.args[1] if len(node.args) > 1 else keywords.get('true', ast.parse('None', mode='eval').body),
                    node.args[2] if len(node.args) > 2 else keywords.get('false', ast.parse('None', mode='eval').body))
    return None


def action_sensitivity_source(node, call_resolver=None, local_names=()):
    """Native button sensitivity, separately from running its action list."""
    if not any(isinstance(item, ast.Call) and isinstance(item.func, ast.Name)
               and item.func.id == 'SensitiveIf' for item in ast.walk(node)):
        return 'True'
    registry = getattr(call_resolver, '__self__', None)

    def native(node, names):
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in names and (not registry or registry.native_action(node.func.id)))

    def choose(test, left, right):
        return left if left == right else '((%s) and (%s)) or (not (%s) and (%s))' % (
            test, left, test, right)

    def conditional(parts, visitor):
        test, yes, no = parts
        return choose(_source(test), visitor(yes), visitor(no))

    def sensitive_type(node):
        branches = _conditional_action(node, registry)
        if branches:
            yes, no = sensitive_type(branches[1]), sensitive_type(branches[2])
            if yes is None or no is None:
                return None
            return conditional(branches, sensitive_type)
        if native(node, ('SensitiveIf',)):
            return 'True'
        if (isinstance(node, (ast.List, ast.Tuple)) or isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and (not registry or registry.native_action(node.func.id))
                or _wrapper_scalar(node, registry, local_names, call_resolver)):
            return 'False'
        return None

    def wrapped(argument, kind):
        if _wrapper_scalar(argument, registry, local_names, call_resolver):
            return _source(argument) if kind == 'SensitiveIf' else 'True'
        branches = _conditional_action(argument, registry)
        return conditional(branches, lambda child: wrapped(child, kind)) if branches else visit(argument)

    def visit(node):
        if isinstance(node, (ast.List, ast.Tuple)):
            # Ren'Py uses the first direct SensitiveIf in an action list.
            values = [visit(item) for item in node.elts]
            result = ' and '.join('(%s)' % value for value in values if value != 'True') or 'True'
            for item, sensitivity in reversed(list(zip(node.elts, values))):
                kind = sensitive_type(item)
                if kind is None:
                    # An opaque action value could itself be SensitiveIf and
                    # override later wrappers. Keep the unresolved route.
                    result = 'True'
                elif kind == 'True':
                    result = sensitivity
                elif kind != 'False':
                    result = choose(kind, sensitivity, result)
            return result
        if native(node, ('SelectedIf', 'SensitiveIf')):
            argument = _wrapper_argument(node)
            if argument is not None:
                return wrapped(argument, node.func.id)
        branches = _conditional_action(node, registry)
        return conditional(branches, visit) if branches else 'True'

    return visit(node)


def analyze_action_source(source, screen_id="", path=(), guard=None,
                          local_names=(), local_owner="", provenance="sl-ast", call_resolver=None,
                          label_names=(), sensitive=False):
    """Parse a Screen Action expression without constructing or executing it."""
    source = python_source(source).strip()
    try:
        tree = ast.parse(source, mode="eval").body
    except Exception as error:
        return ScreenActionIR(
            _action_id(screen_id, path, source), "unknown", guard=guard,
            precision=PrecisionSet("unknown", "unknown", "exact"),
            provenance=provenance, reason="action-parse-error:%s" % error,
        )

    def expression(node):
        return parse_expression_ir(_source(node, source), local_names, local_owner)

    def convert(node, item_path, inherited_guard):
        node_source = _source(node, source)
        action_id = _action_id(screen_id, item_path, node_source)
        if node_source == 'None':
            return ScreenActionIR(action_id, 'presentation', inherited_guard)
        if isinstance(node, (ast.List, ast.Tuple)):
            children = tuple(convert(item, item_path + (index,), inherited_guard)
                             for index, item in enumerate(node.elts))
            precision = "unknown" if any(
                child.precision.topology == "unknown" for child in children
            ) else "exact"
            return ScreenActionIR(action_id, "list", inherited_guard,
                                  children=children,
                                  precision=PrecisionSet(precision, precision, "exact"),
                                  provenance=provenance)
        if isinstance(node, (ast.Str, ast.Num)) or (hasattr(ast, 'Constant') and isinstance(node, ast.Constant)):
            # A literal is not callable. Keep the malformed callback as source
            # evidence, rather than inventing unknown writes to the story state.
            return ScreenActionIR(action_id, 'invalid', inherited_guard,
                                  arguments=(expression(node),), provenance=provenance)
        if isinstance(node, ast.IfExp):
            condition = expression(node.test)
            prefix = "(%s) and " % inherited_guard.source if inherited_guard else ""
            children = tuple(convert(child, item_path + (branch,),
                parse_expression_ir(prefix + guard, local_names, local_owner))
                for child, branch, guard in (
                    (node.body, 'true', '(%s)' % condition.source),
                    (node.orelse, 'false', 'not (%s)' % condition.source)))
            precision = 'unknown' if any(child.precision.topology == 'unknown'
                                         for child in children) else 'exact'
            return ScreenActionIR(action_id, 'if', inherited_guard,
                                  arguments=(condition,), children=children,
                                  precision=PrecisionSet(precision, precision, 'exact'),
                                  provenance=provenance)
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            return ScreenActionIR(
                action_id, "unknown", inherited_guard,
                arguments=(expression(node),),
                precision=PrecisionSet("unknown", "unknown", "exact"),
                provenance=provenance, reason="custom-or-dynamic-action",
            )
        kind = node.func.id
        args = list(node.args)
        registry = getattr(call_resolver, '__self__', None)
        if registry and not registry.native_action(kind):
            return ScreenActionIR(action_id, 'unknown', inherited_guard,
                                  arguments=(expression(node),), precision=PrecisionSet('unknown', 'unknown', 'exact'),
                                  reason='custom-action-constructor:' + kind)
        if kind in ('SelectedIf', 'SensitiveIf'):
            argument = _wrapper_argument(node)
            if argument is not None:
                if _wrapper_scalar(argument, registry, local_names, call_resolver):
                    return ScreenActionIR(action_id, 'presentation', inherited_guard,
                                          arguments=(expression(argument),), provenance=provenance)
                branches = _conditional_action(argument, registry)
                if branches:
                    test, yes, no = branches
                    return convert(ast.IfExp(test=test,
                        body=ast.Call(func=node.func, args=[yes], keywords=[]),
                        orelse=ast.Call(func=node.func, args=[no], keywords=[])),
                        item_path + ('wrapped-conditional',), inherited_guard)
                # Wrapped Actions and action lists run normally. Their result
                # participates in the enclosing list's Return/transfer order.
                return convert(argument, item_path + ('wrapped',), inherited_guard)
        if kind in ("Jump", "Call", "Start", "Replay"):
            from .static_values import constant_value
            keyword_target = next((item.value for item in node.keywords if item.arg == 'label'), None)
            target_node = args[0] if args else keyword_target
            target, known = constant_value(_source(target_node, source)) if target_node is not None else (None, False)
            # A label-existence fallback is a closed target universe even when
            # its selector changes at runtime. Do not freeze it to the export
            # process's current store value.
            if not known and isinstance(target_node, ast.IfExp) and label_names:
                test = target_node.test
                if (isinstance(test, ast.Call) and _source(test.func) == 'renpy.has_label'
                        and len(test.args) == 1 and not test.keywords
                        and _source(test.args[0]) == _source(target_node.body)):
                    def pattern(part):
                        value, closed = constant_value(_source(part))
                        if closed and isinstance(value, str):
                            return re.escape(value)
                        if isinstance(part, ast.BinOp) and isinstance(part.op, ast.Add):
                            return pattern(part.left) + pattern(part.right)
                        return '.*'
                    matcher = re.compile('^(?:%s)$' % pattern(target_node.body))
                    candidates = sorted(name for name in label_names if matcher.match(name))
                    prefix = '(%s) and ' % inherited_guard.source if inherited_guard else ''
                    children = []
                    for index, name in enumerate(candidates):
                        when = '%s == %r' % (_source(target_node.body), name)
                        selected = ast.Call(func=node.func, args=[ast.Str(s=name)] + args[1:],
                                            keywords=[kw for kw in node.keywords if kw.arg != 'label'])
                        children.append(convert(selected, item_path + (index,),
                            parse_expression_ir(prefix + '(' + when + ')', local_names, local_owner)))
                    fallback = ast.Call(func=node.func, args=[target_node.orelse] + args[1:],
                                        keywords=[kw for kw in node.keywords if kw.arg != 'label'])
                    guard = prefix + 'not (%s)' % (' or '.join('(%s == %r)' %
                        (_source(target_node.body), name) for name in candidates) or 'False')
                    children.append(convert(fallback, item_path + ('fallback',),
                        parse_expression_ir(guard, local_names, local_owner)))
                    return ScreenActionIR(action_id, 'if', inherited_guard,
                        children=tuple(children), provenance=provenance)
            target_precision, target_reason = 'exact', ''
            if not known and registry and target_node is not None:
                candidate, closed = registry.scalar_expression_value(target_node, label_names)
                if closed and isinstance(candidate, str):
                    target, known = candidate, True
                    target_precision = 'conservative'
                    target_reason = 'runtime-static-action-target'
            target = target if known and isinstance(target, str) else ('start' if kind == 'Start' and target_node is None else None)
            arguments = tuple(expression(item) for item in args)
            call_arguments = []
            if kind == 'Call':
                from .model import CallArgumentIR
                for argument in args[1:]:
                    starred = isinstance(argument, getattr(ast, 'Starred', ()))
                    value = expression(argument.value if starred else argument)
                    call_arguments.append(CallArgumentIR(len(call_arguments), None, value,
                        '*' if starred else '', value.precision))
                for keyword in node.keywords:
                    if keyword.arg == 'label' and not args:
                        continue
                    value = expression(keyword.value)
                    call_arguments.append(CallArgumentIR(len(call_arguments), keyword.arg, value,
                        '**' if keyword.arg is None else '', value.precision))
            exact = target is not None
            return ScreenActionIR(
                action_id, kind.lower(), inherited_guard, target, None, arguments,
                precision=PrecisionSet(target_precision if exact else "unknown",
                                       "exact" if exact else "unknown", "exact"),
                provenance=provenance,
                reason=target_reason if exact else "dynamic-action-target",
                call_arguments=call_arguments,
            )
        if kind == "Return":
            value = expression(args[0]) if args else parse_expression_ir("None")
            target = SymbolRef.store("_return")
            effect = EffectIR("return_value", target, "set", value, value.reads,
                              (target,), value.precision)
            return ScreenActionIR(action_id, "return", inherited_guard, value=value,
                                  effects=(effect,), precision=PrecisionSet(),
                                  provenance=provenance)
        if kind in ("SetVariable", "ToggleVariable", "IncrementVariable", "SetScreenVariable", "ToggleScreenVariable", "IncrementScreenVariable", "SetLocalVariable", "ToggleLocalVariable", "IncrementLocalVariable"):
            from .static_values import constant_value
            variable, known = constant_value(_source(args[0], source)) if args else (None, False)
            variable = variable if known and isinstance(variable, str) else None
            if variable is None and args and registry:
                candidate, closed = registry.constant_argument(args[0], local_names)
                if not closed:
                    candidate, closed = registry.scalar_expression_value(args[0], label_names)
                if closed and isinstance(candidate, str):
                    variable = candidate
            scoped = "ScreenVariable" in kind or "LocalVariable" in kind
            target = SymbolRef.local(variable, local_owner) if scoped and variable else _symbol_from_name(variable, local_names, local_owner)
            toggle = kind.startswith("Toggle")
            increment = kind.startswith('Increment')
            if increment and len(args) < 2:
                value = parse_expression_ir('1', local_names, local_owner)
            elif not toggle and len(args) > 1:
                value = expression(args[1])
            else:
                value = parse_expression_ir("not %s" % (variable or "__unknown__"),
                                            local_names, local_owner)
            precision = "unknown" if target.kind == "unknown" else value.precision
            effect = EffectIR(
                "toggle" if toggle else "assign", target,
                "toggle" if toggle else "add" if increment else "set", value,
                tuple(value.reads) + ((target,) if toggle or increment else ()),
                (target,), precision,
                "dynamic-variable-target" if target.kind == "unknown" else "",
            )
            return ScreenActionIR(
                action_id, "toggle_variable" if toggle else "increment_variable" if increment else "set_variable",
                inherited_guard, target, value, effects=(effect,),
                precision=PrecisionSet("exact", precision, "exact"), provenance=provenance,
                reason=effect.reason,
            )
        keywords = dict((item.arg, item.value) for item in node.keywords)
        if kind == 'SetDict':
            from .data_types import data_shape
            from .python_semantics import analyze_ir
            values = dict(zip(('dict', 'key', 'value'), args))
            duplicate = set(values) & set(keywords)
            values.update(keywords)
            if len(args) <= 3 and not duplicate and set(values) == {'dict', 'key', 'value'}:
                shape = data_shape(registry, values['dict'], local_names) if registry else None
                if registry is None or shape and shape['type'] == 'container' and shape.get('container_kind') == 'dict':
                    analyzed = analyze_ir('(%s)[%s] = %s' % tuple(_source(values[key])
                        for key in ('dict', 'key', 'value')), local_names, local_owner, call_resolver)
                    return ScreenActionIR(action_id, 'set_dict', inherited_guard,
                        effects=analyzed['effects'], precision=PrecisionSet('exact', analyzed['precision'], 'exact'),
                        provenance=provenance)
        if kind == 'Confirm' and (len(args) >= 2 or 'yes' in keywords):
            # Confirmation chooses an action, not a condition in the game's
            # store. Cancelling without a callback leaves the screen open.
            yes = args[1] if len(args) >= 2 else keywords['yes']
            no = args[2] if len(args) >= 3 else keywords.get('no', ast.parse('None', mode='eval').body)
            children = []
            for answer, child in (('yes', yes), ('no', no)):
                availability = action_sensitivity_source(child, call_resolver, local_names)
                child_guard = inherited_guard
                if availability != 'True':
                    child_guard = parse_expression_ir('(%s) and (%s)' % (
                        inherited_guard.source if inherited_guard else 'True', availability), local_names, local_owner)
                children.append(convert(child, item_path + (answer,), child_guard))
            precision = 'unknown' if any(child.precision.topology == 'unknown'
                                         for child in children) else 'exact'
            return ScreenActionIR(action_id, 'confirm', inherited_guard,
                                  children=children,
                                  precision=PrecisionSet(precision, precision, 'exact'),
                                  provenance=provenance)
        if kind == "If" and (args or 'expression' in keywords):
            condition = expression(args[0] if args else keywords['expression'])
            from .static_values import constant_value
            known_value, known = constant_value(condition.source)
            if known:
                index, keyword = (1, 'true') if known_value else (2, 'false')
                selected = args[index] if len(args) > index else keywords.get(keyword, ast.parse('None', mode='eval').body)
                return convert(selected, item_path + (keyword,), inherited_guard)
            prefix = "(%s) and " % inherited_guard.source if inherited_guard else ""
            true_guard = parse_expression_ir(prefix + "(%s)" % condition.source, local_names, local_owner)
            false_guard = parse_expression_ir(prefix + "not (%s)" % condition.source,
                                              local_names, local_owner)
            true = args[1] if len(args) >= 2 else keywords.get('true', ast.parse('None', mode='eval').body)
            false = args[2] if len(args) >= 3 else keywords.get('false', ast.parse('None', mode='eval').body)
            children = [convert(true, item_path + ('true',), true_guard),
                        convert(false, item_path + ('false',), false_guard)]
            return ScreenActionIR(
                action_id, "if", inherited_guard, arguments=(condition,), children=children,
                precision=PrecisionSet("exact", condition.precision, "exact"),
                provenance=provenance,
            )
        if kind == 'Function' and args and call_resolver:
            from .python_semantics import analyze_ir
            call = ast.Call(func=args[0], args=args[1:],
                            keywords=[item for item in node.keywords if item.arg != '_update_screens'])
            analyzed = analyze_ir(_source(call), local_names, local_owner, call_resolver)
            registry = getattr(call_resolver, '__self__', None)
            effect = analyzed['effects'][-1] if analyzed['effects'] else None
            behavior = registry.return_behavior(effect) if registry and effect else 'unknown'
            uncertain = analyzed['precision'] == 'unknown' or behavior != 'none'
            return ScreenActionIR(action_id, 'callback', inherited_guard,
                                  arguments=(expression(call),), effects=analyzed['effects'],
                                  precision=PrecisionSet('unknown' if uncertain else 'exact', analyzed['precision'], 'exact'),
                                  provenance=provenance, reason='callback-return' if behavior != 'none' else '')
        if kind in ("Play", "Stop", "Queue", "NullAction", "Hide", "Show", "ShowTransient",
                    "ToggleScreen", "ShowMenu", "Notify", "OpenURL", 'Preference', 'Skip',
                    'QuickSave', 'QuickLoad', 'FileSave', 'FileLoad', 'FileDelete', 'With'):
            return ScreenActionIR(action_id, "presentation", inherited_guard,
                                  arguments=tuple(expression(item) for item in args),
                                  precision=PrecisionSet(), provenance=provenance)
        if kind in ("MainMenu", "Quit", "EndReplay"):
            return ScreenActionIR(action_id, "end", inherited_guard,
                                  arguments=tuple(expression(item) for item in args),
                                  precision=PrecisionSet(), provenance=provenance)
        if kind == "Rollback":
            effect = EffectIR("rollback", may_write=(SymbolRef.unknown(),), precision="conservative")
            return ScreenActionIR(action_id, "rollback", inherited_guard, effects=(effect,),
                                  precision=PrecisionSet("exact", "conservative", "exact"), provenance=provenance)
        return ScreenActionIR(
            action_id, "unknown", inherited_guard,
            arguments=tuple(expression(item) for item in args),
            precision=PrecisionSet("unknown", "unknown", "exact"),
            provenance=provenance, reason="unsupported-action:%s" % kind,
        )

    if sensitive:
        availability = action_sensitivity_source(tree, call_resolver, local_names)
        if availability != 'True':
            guard = parse_expression_ir('(%s) and (%s)' % (
                guard.source if guard else 'True', availability), local_names, local_owner)
    return convert(tree, tuple(path or ()), guard)


def call_screen(node, lookup=None):
    source_text = str(getattr(node, "line", "") or "").strip()
    if source_text and not re.match(r'call\s+screen\b', source_text):
        return None, []
    parsed = getattr(node, "parsed", None)
    if isinstance(parsed, (tuple, list)) and len(parsed) > 1 and isinstance(parsed[1], dict) and parsed[1].get("expression"):
        from .static_values import constant_value
        name, known = constant_value(parsed[1].get("name", ""))
        if known and isinstance(name, str):
            return name, []
    match = re.match(r"call\s+screen\s+([A-Za-z_][A-Za-z0-9_]*)\b", source_text)
    if match is None:
        return None, []
    labels = []
    for string in re.finditer(r"(['\"])([^'\"]+)\1", source_text):
        label = string.group(2)
        if lookup is None or lookup(label) is not None:
            if label not in labels:
                labels.append(label)
    return match.group(1), labels


def shown_screen(node):
    """Resolve show-screen text bindings without adding blocking control flow."""
    text = str(getattr(node, 'line', '') or '').strip()
    if not re.match(r'show\s+screen\b', text):
        return None
    parsed = getattr(node, 'parsed', None)
    data = parsed[1] if isinstance(parsed, (tuple, list)) and len(parsed) > 1 and isinstance(parsed[1], dict) else {}
    if data.get('expression'):
        from .static_values import constant_value
        value, known = constant_value(data.get('name', ''))
        return value if known and isinstance(value, str) else None
    match = re.match(r'show\s+screen\s+([A-Za-z_][A-Za-z0-9_]*)\b', text)
    return match.group(1) if match else None


def python_screen_call(node, registry, local_names=(), local_owner=""):
    """Recognize a direct native blocking screen call and its result targets."""
    from .engine_contracts import native_function
    from .python_semantics import _target_symbol
    from .runtime_compat import SimpleNamespace
    from .static_values import constant_value
    if type(node).__name__ != 'Python':
        return None
    try:
        body = ast.parse(python_source(getattr(getattr(node, 'code', None), 'source', ''))).body
    except SyntaxError:
        return None
    if len(body) != 1 or not isinstance(body[0], (ast.Expr, ast.Assign)):
        return None
    statement = body[0]
    call = statement.value
    if not isinstance(call, ast.Call) or any(
            isinstance(part, ast.Name) and part.id in local_names for part in ast.walk(call.func)):
        return None
    candidate = registry.value(call.func)
    if not native_function(candidate, 'call_screen', ('renpy.exports', 'renpy.exports.statementexports')):
        return None
    target = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == '_screen_name'), None)
    name, known = constant_value(_source(target)) if target is not None else (None, False)
    if not known or not isinstance(name, str) or name not in registry.screens:
        return None
    targets = tuple(_target_symbol(target, local_names, local_owner)
                    for target in statement.targets) if isinstance(statement, ast.Assign) else ()
    if any(target.kind not in ('store', 'local', 'persistent') for target in targets):
        return None
    arguments = [(None, _source(value)) for value in call.args[1:]] + [
        (keyword.arg, _source(keyword.value)) for keyword in call.keywords if keyword.arg != '_screen_name']
    invocation = SimpleNamespace(line='call screen ' + name,
        parsed=((), {'name': name, 'arguments': SimpleNamespace(arguments=arguments)}))
    return invocation, targets


def screen_control_keywords(node):
    """Native display controls consumed before screen parameter binding."""
    calling = call_screen(node)[0] is not None
    if not calling and shown_screen(node) is None:
        return ()
    display = ('_layer', '_tag', '_zorder', '_widget_properties', '_transient')
    return display + ('_with_none', '_mode') if calling else display



def screen_call_bindings(node, record, registry=None, caller_scope=((), ''), argument_types=None):
    """Bind screen formals to call syntax, including closed argument unpacking."""
    from .call_semantics import argument_entries
    from .static_values import constant_value
    parsed = getattr(node, "parsed", None)
    data = parsed[1] if isinstance(parsed, (tuple, list)) and len(parsed) > 1 and isinstance(parsed[1], dict) else {}
    arguments = argument_entries(data.get("arguments"))
    if not data:
        name = call_screen(node)[0] or shown_screen(node)
        text = str(getattr(node, "line", "") or "")
        suffix = text[text.find(name) + len(name):].strip() if name else ""
        if suffix.startswith("("):
            import tokenize
            level, stop = 0, None
            for token in tokenize.generate_tokens(io.StringIO(suffix).readline):
                if token[1] == "(": level += 1
                elif token[1] == ")":
                    level -= 1
                    if not level:
                        stop = sum(len(line) for line in suffix.splitlines(True)[:token[3][0] - 1]) + token[3][1]
                        break
            if stop is not None:
                call = ast.parse(name + suffix[:stop], mode="eval").body
                from .runtime_compat import SimpleNamespace
                starred = getattr(ast, 'Starred', ())
                arguments = argument_entries(SimpleNamespace(
                    arguments=[(None, _source(value.value) if isinstance(value, starred) else _source(value))
                               for value in call.args] + [(item.arg, _source(item.value)) for item in call.keywords],
                    starred_indexes=[i for i, value in enumerate(call.args) if isinstance(value, starred)],
                    doublestarred_indexes=[len(call.args) + i for i, item in enumerate(call.keywords) if item.arg is None],
                    extrapos=_source(call.starargs) if getattr(call, 'starargs', None) is not None else None,
                    extrakw=_source(call.kwargs) if getattr(call, 'kwargs', None) is not None else None))
    declarations = record.get("parameter_declarations") or [(name, None) for name in record.get("parameters", ())]
    if (registry is not None and argument_types and len(arguments) == 1 and len(declarations) == 1
            and len(declarations[0]) > 2 and declarations[0][2] == 2):
        argument = arguments[0]
        if not isinstance(argument, tuple) and argument.unpacking == '*':
            from .data_types import data_shape
            value = ast.parse(argument.expression.source, mode='eval').body
            shape = (data_shape(registry, value, caller_scope[0], local_types=argument_types)
                     if isinstance(value, ast.Name) and value.id in argument_types else None)
            if shape and shape['type'] == 'container' and shape.get('container_kind') == 'sequence':
                return {declarations[0][0]: argument.expression.source}, ''
    positional, keywords = [], {}
    for argument in arguments:
        if isinstance(argument, tuple):
            key, source = argument; unpacking = ""
        else:
            key, source, unpacking = argument.keyword, argument.expression.source, argument.unpacking
        if unpacking:
            value, known = constant_value(source)
            if not known:
                return {}, "dynamic-screen-argument-unpacking"
            if unpacking == "*" and isinstance(value, (tuple, list)):
                positional.extend(repr(item) for item in value)
            elif unpacking == "**" and isinstance(value, dict):
                keywords.update((name, repr(item)) for name, item in value.items())
            else:
                return {}, "invalid-screen-argument-unpacking"
        elif key is None:
            positional.append(source)
        else:
            if key in keywords: return {}, "duplicate-screen-argument:%s" % key
            keywords[key] = source
    # Both native display APIs consume their own controls. A `use` invocation
    # still passes identically named parameters directly to the child screen.
    for keyword in screen_control_keywords(node):
        keywords.pop(keyword, None)
    bindings = {}
    index, consumed = 0, set()
    for declaration in declarations:
        name, default = declaration[:2]
        kind = declaration[2] if len(declaration) > 2 else 1
        if kind == 2:
            bindings[name] = '(%s)' % ''.join('(%s), ' % value for value in positional[index:]); index = len(positional)
        elif kind == 4:
            bindings[name] = '{%s}' % ', '.join('%r: (%s)' % (key, source) for key, source in keywords.items() if key not in consumed)
            consumed.update(keywords)
        elif kind in (0, 1) and index < len(positional):
            if name in keywords: return bindings, "duplicate-screen-argument:%s" % name
            bindings[name] = positional[index]; index += 1
        elif kind != 0 and name in keywords:
            bindings[name] = keywords[name]; consumed.add(name)
        elif default is not None: bindings[name] = default
        else: return bindings, "missing-screen-argument:%s" % name
    if index < len(positional) or set(keywords) - consumed:
        return bindings, "unexpected-screen-arguments"
    return bindings, ""


def screen_scoped_bindings(item, bindings):
    """Screen locals and loop targets shadow caller parameter bindings."""
    shadowed = set(item.get('locals', {}))
    shadowed.update(node.id for loop in item.get('loops', ())
                    for node in ast.walk(ast.parse(loop['variable'], mode='eval'))
                    if isinstance(node, ast.Name))
    return {name: value for name, value in bindings.items() if name not in shadowed}


def _screen_loop_scopes(item, bindings, unknown, registry=None):
    from .static_values import constant_value, substitute_source
    scopes = [bindings]

    def unpack(target, value, scope):
        if isinstance(target, ast.Name):
            scope[target.id] = _source(value) if isinstance(value, ast.AST) else repr(value)
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)) and len(target.elts) == len(value.elts):
            for child, element in zip(target.elts, value.elts):
                unpack(child, element, scope)
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (list, tuple)) and len(target.elts) == len(value):
            for child, element in zip(target.elts, value):
                unpack(child, element, scope)
        else:
            raise ValueError('unsupported-screen-loop-target')

    loops = item.get('loops', ())
    for loop_index, loop in enumerate(loops):
        remaining = {'loops': loops[loop_index:]}
        expanded = []
        for scope in scopes:
            expression = substitute_source(loop['expression'], scope)
            values, known = constant_value(expression)
            if not known and registry and hasattr(registry, 'value'):
                from .screen_values import expand_source
                symbolic = ast.parse(expand_source(expression, registry), mode='eval').body
                if isinstance(symbolic, (ast.List, ast.Tuple)):
                    values, known = symbolic.elts, True
            if not known or not isinstance(values, (list, tuple, dict, str, range)):
                unknown.append('dynamic-screen-loop')
                return [screen_scoped_bindings(remaining, scope) for scope in scopes]
            if len(values) + len(expanded) > 256:
                unknown.append('screen-loop-expansion-limit')
                return [screen_scoped_bindings(remaining, scope) for scope in scopes]
            try:
                target = ast.parse(loop['variable'], mode='eval').body
                for value in values:
                    bound = dict(scope); unpack(target, value, bound); expanded.append(bound)
            except (SyntaxError, ValueError):
                unknown.append('unsupported-screen-loop-target')
                return [screen_scoped_bindings(remaining, scope) for scope in scopes]
        scopes = expanded
    return scopes


def screen_use_invocation(used, bindings):
    """Adapt a parsed nested use to the normal screen argument binder."""
    from .runtime_compat import SimpleNamespace, string_types
    from .static_values import substitute_source
    if isinstance(used, string_types):
        used = {'name': used, 'arguments': []}
    entries = used.get('arguments', ())
    arguments = SimpleNamespace(
        arguments=[(item[0], substitute_source(item[1], bindings)) for item in entries],
        starred_indexes=[index for index, item in enumerate(entries) if len(item) > 2 and item[2] == '*'],
        doublestarred_indexes=[index for index, item in enumerate(entries) if len(item) > 2 and item[2] == '**'])
    return SimpleNamespace(parsed=((), {'name': used.get('name'), 'arguments': arguments}))


def screen_action_calls(node, registry, guard='True'):
    """Native screen actions, with the condition that selects each action."""
    from .static_values import constant_value
    value, known = constant_value(guard)
    if known and not value:
        return
    if isinstance(node, (ast.List, ast.Tuple)):
        for child in node.elts:
            for item in screen_action_calls(child, registry, guard):
                yield item
    elif isinstance(node, ast.IfExp):
        for child, condition in ((node.body, _source(node.test)), (node.orelse, 'not (%s)' % _source(node.test))):
            for item in screen_action_calls(child, registry, '(%s) and (%s)' % (guard, condition)):
                yield item
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and registry.native_action(node.func.id):
        if node.func.id in ('SelectedIf', 'SensitiveIf'):
            child = _wrapper_argument(node)
            if child is not None:
                for item in screen_action_calls(child, registry, guard):
                    yield item
        elif node.func.id == 'Confirm':
            keywords = {item.arg: item.value for item in node.keywords}
            for position, name in ((1, 'yes'), (2, 'no')):
                child = node.args[position] if len(node.args) > position else keywords.get(name)
                if child is not None:
                    for item in screen_action_calls(child, registry, guard):
                        yield item
        elif node.func.id == 'If':
            keywords = {item.arg: item.value for item in node.keywords}
            test = node.args[0] if node.args else keywords.get('expression')
            if test is None:
                return
            for position, name in ((1, 'true'), (2, 'false')):
                child = node.args[position] if len(node.args) > position else keywords.get(name)
                if child is not None:
                    condition = _source(test) if name == 'true' else 'not (%s)' % _source(test)
                    for item in screen_action_calls(child, registry, '(%s) and (%s)' % (guard, condition)):
                        yield item
        elif node.func.id in ('Show', 'ShowTransient', 'ToggleScreen', 'Hide'):
            yield node, guard


def screen_action_invocation(call, default_screen=None):
    """Show's second positional argument is a transition, not a screen formal."""
    from .static_values import constant_value
    keywords = [(item.arg, _source(item.value)) for item in call.keywords]
    legacy_kwargs = getattr(call, 'kwargs', None)
    if legacy_kwargs is not None:
        keywords.append((None, _source(legacy_kwargs)))
    expanded, dynamic_keywords = [], False
    for key, expression in keywords:
        if key is None:
            value, closed = constant_value(expression)
            if closed and isinstance(value, dict):
                expanded.extend((name, repr(element)) for name, element in value.items())
                continue
            dynamic_keywords = True
        expanded.append((key, expression))
    target = _source(call.args[0]) if call.args else next((value for key, value in expanded if key == 'screen'), '')
    if not target and isinstance(call.func, ast.Name) and call.func.id == 'Hide' and default_screen:
        target = repr(default_screen)
    name, known = constant_value(target)
    if not known or not isinstance(name, str):
        return None
    reserved = ('screen', 'transition', '_layer', '_zorder', '_tag', '_widget_properties', '_transient')
    entries = [[None, _source(item.value) if isinstance(item, getattr(ast, 'Starred', ())) else _source(item),
                '*' if isinstance(item, getattr(ast, 'Starred', ())) else ''] for item in call.args[2:]]
    legacy_starargs = getattr(call, 'starargs', None)
    if legacy_starargs is not None:
        entries.append([None, _source(legacy_starargs), '*'])
    for key, expression in expanded:
        if key in reserved:
            continue
        entries.append([key, expression, '**' if key is None else ''])
    invocation = screen_use_invocation({'name': name, 'arguments': entries}, {})
    invocation.parsed[1]['native_keywords'] = dict((key, value) for key, value in expanded if key is not None)
    invocation.parsed[1]['dynamic_keywords'] = dynamic_keywords
    return invocation


def instantiate_screen_texts(node, record, records=None, active=(), registry=None):
    """Keep guarded text expressions, including unresolved dynamic loop sites."""
    from .static_values import constant_value, substitute_source
    bindings, error = screen_call_bindings(node, record)
    for index, text in enumerate(record.get('texts', ())):
        unknown = [error] if error else []
        for scope in _screen_loop_scopes(text, bindings, unknown):
            guard = substitute_source(text.get('guard') or 'True', scope)
            value, known = constant_value(guard)
            if known and not value:
                continue
            yield dict(source=substitute_source(text['source'], scope), guard=guard,
                       index=index, unknown_reasons=list(unknown), loops=text.get('loops', ()))
    if not records or record['name'] in active:
        return
    from .runtime_compat import string_types
    active = active + (record['name'],)
    for use_index, used in enumerate(record.get('uses', ())):
        used = {'name': used} if isinstance(used, string_types) else used
        child = records.get(used.get('name'))
        if child is None or child['name'] in active:
            continue
        unknown = [error] if error else []
        for iteration, scope in enumerate(_screen_loop_scopes(used, bindings, unknown)):
            guard = substitute_source(used.get('guard') or 'True', scope)
            value, known = constant_value(guard)
            if known and not value:
                continue
            invocation = screen_use_invocation(used, scope)
            for text in instantiate_screen_texts(invocation, child, records, active, registry):
                yield dict(text, guard=text['guard'] if guard == 'True' else '(%s) and (%s)' % (guard, text['guard']),
                           index='use:%s:%s/%s' % (use_index, iteration, text['index']),
                           unknown_reasons=list(unknown) + text['unknown_reasons'])
    if registry:
        for action_index, item in enumerate(record.get('actions', ())):
            item = item if isinstance(item, dict) else {'source': item}
            unknown = [error] if error else []
            for iteration, scope in enumerate(_screen_loop_scopes(item, bindings, unknown)):
                action = substitute_source(item['source'], scope)
                guard = substitute_source(item.get('guard') or 'True', scope)
                try:
                    tree = ast.parse(action, mode='eval').body
                except SyntaxError:
                    continue
                for call_index, (call, when) in enumerate(screen_action_calls(tree, registry, guard)):
                    if call.func.id == 'Hide':
                        continue
                    invocation = screen_action_invocation(call)
                    child = records.get(invocation.parsed[1]['name']) if invocation else None
                    if child is None or child['name'] in active:
                        continue
                    for text in instantiate_screen_texts(invocation, child, records, active, registry):
                        yield dict(text, guard=text['guard'] if when == 'True' else '(%s) and (%s)' % (when, text['guard']),
                            index='action:%s:%s:%s/%s' % (action_index, iteration, call_index, text['index']),
                            unknown_reasons=list(unknown) + text['unknown_reasons'])
