"""Ordered Python operations and effect summaries, without executing game code."""
import ast
from .runtime_compat import literal_node, string_types, text as text_value, python_source, parse_python

from .expressions import parse_expression_ir, source, statement_reads
from .model import EffectIR, SymbolRef


def program(source_text, local_names=(), local_owner="", call_resolver=None, initial_strings=()):
    from .python_semantics import _target_symbol, call_may_write_store
    from .function_effects import plain_scalar
    source_text = python_source(source_text)
    effects, controls = [], []
    strings = set(initial_strings)
    scopes = []
    exception_states = []
    executable_stack = set()

    def scoped(effect):
        effect.scopes = tuple(scopes) + effect.scopes
        if scopes and effect.precision == 'exact':
            effect.precision = 'conservative'
        from .narrative_scope import overlaps
        strings.difference_update(name for name in tuple(strings) if any(
            symbol.kind == 'unknown' or overlaps(symbol.display(), name) for symbol in effect.may_write))
        return effect

    def expression(node):
        return parse_expression_ir(source(node), local_names, local_owner)

    def literal_bindings(target, value):
        if isinstance(target, (ast.Tuple, ast.List)):
            if not isinstance(value, (ast.Tuple, ast.List)) or len(target.elts) != len(value.elts):
                return None
            result = []
            for child, item in zip(target.elts, value.elts):
                bound = literal_bindings(child, item)
                if bound is None:
                    return None
                result.extend(bound)
            return result
        if not isinstance(target, (ast.Name, ast.Attribute, ast.Subscript)):
            return None
        literal = expression(value)
        return [(target, value)] if literal.constant_known and plain_scalar(literal.constant_value) else None

    def unknown(node, reason, guard=""):
        effect = EffectIR("unknown", expression=expression(node),
                          may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                          precision="unknown", reason=reason,
                          guard=parse_expression_ir(guard, local_names, local_owner) if guard else None)
        effects.append(scoped(effect))
        return effect

    def calls(node, guard=""):
        # Evaluation order matters, including nested calls in arguments.
        if isinstance(node, ast.Lambda):
            for default in list(node.args.defaults) + list(getattr(node.args, 'kw_defaults', ())):
                if default is not None:
                    calls(default, guard)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)) and hasattr(call_resolver, 'iteration'):
            checkpoint = call_resolver.checkpoint()
            for generator in node.generators:
                calls(generator.iter, guard)
                call_resolver.iteration(generator.target, generator.iter)
                for condition in generator.ifs:
                    calls(condition, guard)
            if isinstance(node, ast.DictComp):
                calls(node.key, guard)
                calls(node.value, guard)
            else:
                calls(node.elt, guard)
            call_resolver.restore(checkpoint)
            return
        if isinstance(node, ast.Attribute) and hasattr(call_resolver, 'attribute'):
            calls(node.value, guard)
            effect = call_resolver.attribute(node, local_names, local_owner)
            if effect is not None:
                if guard:
                    effect.guard = parse_expression_ir(guard, local_names, local_owner)
                effects.append(scoped(effect))
            return
        if isinstance(node, ast.Call):
            calls(node.func, guard)
            for child in node.args:
                calls(child, guard)
            for child in node.keywords:
                calls(child.value, guard)
            name = source(node.func)
            effect = call_resolver(node, local_names, local_owner) if call_resolver else None
            string_method = (isinstance(node.func, ast.Attribute)
                             and isinstance(node.func.value, ast.Name)
                             and node.func.value.id in strings
                             and node.func.attr in ("strip", "lstrip", "rstrip", "lower", "upper", "replace", "title"))
            if effect is None and not string_method and call_may_write_store(name):
                effect = EffectIR("unknown", expression=expression(node),
                                  may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                                  precision="unknown", reason="python-call")
            if effect is not None:
                if guard:
                    effect.guard = parse_expression_ir(guard, local_names, local_owner)
                effects.append(scoped(effect))
            return
        if isinstance(node, ast.BoolOp):
            terms = []
            for child in node.values:
                when = " and ".join(([guard] if guard else []) + terms)
                calls(child, when)
                term = "(%s)" % source(child)
                terms.append(term if isinstance(node.op, ast.And) else "not " + term)
            return
        if isinstance(node, ast.IfExp):
            calls(node.test, guard)
            proven = call_resolver.truth(node.test) if hasattr(call_resolver, 'truth') else None
            if proven is not None:
                calls(node.body if proven else node.orelse, guard)
                return
            calls(node.body, " and ".join(([guard] if guard else []) + ["(%s)" % source(node.test)]))
            calls(node.orelse, " and ".join(([guard] if guard else []) + ["not (%s)" % source(node.test)]))
            return
        for child in ast.iter_child_nodes(node):
            calls(child, guard)

    def call_effects(node, guard):
        start = len(effects)
        calls(node, guard)
        return [effect.to_dict() for effect in effects[start:]]

    def assign(target, value, operator, guard):
        expr = expression(value)
        symbol = _target_symbol(target, local_names, local_owner)
        writes = call_resolver.target(target) if hasattr(call_resolver, 'target') and isinstance(target, (ast.Attribute, ast.Subscript)) else ()
        effect = EffectIR("assign", symbol, operator, expr, expr.reads, writes,
                          expr.precision if expr.precision != "exact" else symbol.precision,
                          "", expr.constant_known, expr.constant_value,
                          parse_expression_ir(guard, local_names, local_owner) if guard else None)
        effects.append(scoped(effect))
        return effect.to_dict()

    def target_calls(target, value, node, guard):
        if not isinstance(target, (ast.Attribute, ast.Subscript)):
            return []
        if isinstance(target, ast.Attribute) and hasattr(call_resolver, 'setter'):
            assigned = value
            if isinstance(node, ast.AugAssign):
                read = ast.Attribute(value=target.value, attr=target.attr, ctx=ast.Load())
                assigned = ast.BinOp(left=read, op=node.op, right=value)
            effect = call_resolver.setter(target, assigned, local_names, local_owner)
            if effect is not None:
                added = call_effects(target.value, guard)
                if isinstance(node, ast.AugAssign):
                    added.extend(call_effects(read, guard))
                if guard:
                    effect.guard = parse_expression_ir(guard, local_names, local_owner)
                effects.append(scoped(effect))
                added.append(effect.to_dict())
                return added
        return call_effects(target, guard)

    def exception_body(body, phase, guard, exception=''):
        scopes.append({'kind': 'exception', 'phase': phase, 'exception': exception})
        result = statements(body, guard)
        scopes.pop()
        return result

    def statements(body, guard=""):
        result = []
        for node in body:
            if exception_states and hasattr(call_resolver, 'checkpoint'):
                for states in exception_states:
                    states.append(call_resolver.checkpoint())
            kind = type(node).__name__
            if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                    and hasattr(call_resolver, 'executable_sources')):
                executable = call_resolver.executable_sources(node.value)
                texts = executable['texts'] if executable else None
                key = tuple(texts or ())
                if texts and key not in executable_stack and len(executable_stack) < 8:
                    try:
                        variants = [parse_python(text).body for text in texts]
                    except SyntaxError:
                        variants = []
                    def supported_statement(statement):
                        if not isinstance(statement, (ast.Expr, ast.Assign, ast.AugAssign, ast.Pass)):
                            return False
                        targets = statement.targets if isinstance(statement, ast.Assign) else (
                            [statement.target] if isinstance(statement, ast.AugAssign) else [])
                        bindings = [target for target in targets if isinstance(target, ast.Name)]
                        # A proven native globals() maps direct name writes to
                        # the function's global namespace. Implicit exec locals,
                        # nested binders and control transfers stay opaque.
                        return not any(
                            isinstance(part, ast.Name) and isinstance(part.ctx, (ast.Store, ast.Del))
                            and not (executable['global_scope'] and part in bindings)
                            or isinstance(part, (ast.Lambda, ast.Yield))
                            or type(part).__name__ in ('YieldFrom', 'Await')
                            for part in ast.walk(statement))
                    supported = variants and all(supported_statement(statement)
                        for variant in variants for statement in variant)
                    if supported:
                        branch = variants[-1]
                        for text, variant in reversed(list(zip(texts[:-1], variants[:-1]))):
                            test = ast.Compare(left=node.value.args[0], ops=[ast.Eq()], comparators=[literal_node(text)])
                            branch = [ast.If(test=test, body=variant, orelse=branch)]
                        executable_stack.add(key)
                        result.extend(statements(branch, guard))
                        executable_stack.remove(key)
                        continue
            if isinstance(node, (ast.Assign, ast.AugAssign)) or kind == "AnnAssign":
                value = node.value
                if value is None:
                    continue
                rhs_effects = call_effects(value, guard)
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                operator = type(node.op).__name__.lower() if isinstance(node, ast.AugAssign) else "set"
                unpacked = ([literal_bindings(target, value) for target in targets]
                            if isinstance(node, ast.Assign) and all(isinstance(target, (ast.Tuple, ast.List)) for target in targets)
                            else None)
                if (unpacked is not None and any(items is None for items in unpacked)
                        and hasattr(call_resolver, 'unpack_bindings')):
                    unpacked = [call_resolver.unpack_bindings(target, value) for target in targets]
                if unpacked is not None and all(items is not None for items in unpacked):
                    # Literal leaves survive arbitrary target writes. Proven
                    # tuple reads bind only names that leave the RHS intact.
                    for target, item in [pair for group in unpacked for pair in group]:
                        rhs_effects.extend(target_calls(target, item, node, guard))
                        result.append({'op': 'assign', 'effects': [assign(target, item, operator, guard)],
                                       'targets': [source(target)], 'operator': operator,
                                       'call_effects': rhs_effects})
                        rhs_effects = []
                        if hasattr(call_resolver, 'assignment'):
                            call_resolver.assignment(target, item)
                        if isinstance(target, ast.Name):
                            if isinstance(expression(item).constant_value, string_types):
                                strings.add(target.id)
                            else:
                                strings.discard(target.id)
                    continue
                literal = expression(value)
                # A scalar literal is immutable and independent of target writes.
                # Other chained RHS values need an evaluated-value/alias snapshot
                # before their target analysis can safely be interleaved.
                ordered_targets = (len(targets) > 1 and literal.constant_known
                                   and plain_scalar(literal.constant_value))
                for target in targets:
                    rhs_effects.extend(target_calls(target, value, node, guard))
                    if ordered_targets:
                        result.append({"op": "assign", "effects": [assign(target, value, operator, guard)],
                                       "targets": [source(target)], "operator": operator,
                                       "call_effects": rhs_effects})
                        rhs_effects = []
                        if hasattr(call_resolver, 'assignment'):
                            call_resolver.assignment(target, value)
                if not ordered_targets:
                    result.append({"op": "assign", "effects": [assign(target, value, operator, guard) for target in targets],
                                   "targets": [source(target) for target in targets], "operator": operator,
                                   "call_effects": rhs_effects})
                    if hasattr(call_resolver, 'assignment'):
                        for target in targets:
                            inferred = ast.BinOp(left=target, op=node.op, right=value) if isinstance(node, ast.AugAssign) else value
                            call_resolver.assignment(target, inferred)
                for target in targets:
                    if isinstance(target, ast.Name):
                        name = source(value.func) if isinstance(value, ast.Call) else ""
                        literal = expression(value)
                        if name == "renpy.input" or literal.constant_known and isinstance(literal.constant_value, string_types) or (
                                isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                                and isinstance(value.func.value, ast.Name) and value.func.value.id in strings):
                            strings.add(target.id)
                        else:
                            strings.discard(target.id)
            elif isinstance(node, ast.Delete):
                targets = []
                def flatten(target):
                    if isinstance(target, (ast.Tuple, ast.List)):
                        for item in target.elts:
                            flatten(item)
                    else:
                        targets.append(target)
                for target in node.targets:
                    flatten(target)
                for target in targets:
                    added = call_effects(target, guard)
                    symbol = _target_symbol(target, local_names, local_owner)
                    writes = call_resolver.target(target) if hasattr(call_resolver, 'target') else (symbol,)
                    effect = EffectIR('delete', symbol, 'delete', expression(target), may_write=writes,
                                      precision=symbol.precision,
                                      guard=parse_expression_ir(guard, local_names, local_owner) if guard else None)
                    effects.append(scoped(effect))
                    result.append({'op': 'delete', 'effects': [effect.to_dict()], 'targets': [source(target)],
                                   'call_effects': added})
                    if hasattr(call_resolver, 'deleted'):
                        call_resolver.deleted(target)
                    if isinstance(target, ast.Name):
                        strings.discard(target.id)
            elif isinstance(node, ast.Expr):
                added = call_effects(node.value, guard)
                result.append({"op": "expression", "expression": expression(node.value).to_dict(), 'call_effects': added})
            elif isinstance(node, ast.If):
                test_effects = call_effects(node.test, guard)
                test = expression(node.test)
                controls.extend(test.reads)
                proven = call_resolver.truth(node.test) if hasattr(call_resolver, 'truth') else None
                if proven is not None:
                    # Keep condition evaluation, then only the feasible arm.
                    result.append({'op': 'expression', 'expression': test.to_dict(), 'call_effects': test_effects})
                    branch = statements(node.body if proven else node.orelse, guard)
                    result.extend(branch)
                    if branch and branch[-1]['op'] in ('return', 'raise', 'break', 'continue'):
                        break
                    continue
                before = set(strings)
                checkpoint = call_resolver.checkpoint() if hasattr(call_resolver, 'checkpoint') else None
                positive = "(%s) and (%s)" % (guard, test.source) if guard else test.source
                negative = " and ".join(([guard] if guard else []) + ["not (%s)" % test.source])
                if hasattr(call_resolver, 'assume'):
                    call_resolver.assume(node.test, True)
                yes = statements(node.body, positive)
                after_yes = set(strings)
                left = call_resolver.checkpoint() if checkpoint is not None else None
                if checkpoint is not None:
                    call_resolver.restore(checkpoint)
                strings.clear(); strings.update(before)
                if hasattr(call_resolver, 'assume'):
                    call_resolver.assume(node.test, False)
                no = statements(node.orelse, negative)
                yes_exits = bool(yes and yes[-1]['op'] in ('return', 'raise'))
                no_exits = bool(no and no[-1]['op'] in ('return', 'raise'))
                if no_exits and not yes_exits:
                    strings.clear(); strings.update(after_yes)
                    if checkpoint is not None:
                        call_resolver.restore(left)
                elif not yes_exits:
                    strings.intersection_update(after_yes)
                if checkpoint is not None and not yes_exits and not no_exits:
                    call_resolver.merge(left)
                result.append({"op": "if", "condition": test.to_dict(), "body": yes, "else": no,
                               'call_effects': test_effects})
                if yes_exits and no_exits:
                    break
            elif isinstance(node, (ast.For, ast.While)):
                checkpoint = call_resolver.checkpoint() if hasattr(call_resolver, 'checkpoint') else None
                test_node = node.iter if isinstance(node, ast.For) else node.test
                test_effects = call_effects(test_node, guard)
                test = expression(test_node)
                controls.extend(test.reads)
                if (isinstance(node, ast.For) and hasattr(call_resolver, 'empty_iteration')
                        and call_resolver.empty_iteration(node.iter)):
                    result.append({'op': 'expression', 'expression': test.to_dict(),
                                   'call_effects': test_effects})
                    branch = statements(node.orelse, guard)
                    result.extend(branch)
                    if branch and branch[-1]['op'] in ('return', 'raise', 'break', 'continue'):
                        break
                    continue
                if isinstance(node, ast.For) and hasattr(call_resolver, 'iteration'):
                    nonempty = call_resolver.iteration(node.target, node.iter)
                    if nonempty and checkpoint is not None:
                        # The target is definitely bound when the iterable has
                        # a proven positive length. Still merge body writes
                        # with this entry state for break/continue paths.
                        checkpoint = call_resolver.checkpoint()
                item = {"op": "for" if isinstance(node, ast.For) else "while",
                        "expression": test.to_dict(), "body": statements(node.body, guard),
                        "else": statements(node.orelse, guard), 'call_effects': test_effects}
                if isinstance(node, ast.For):
                    item["target"] = source(node.target)
                # Body effects are possible effects, not one execution of the loop.
                item["effects_are_repeated"] = True
                if checkpoint is not None:
                    call_resolver.merge(checkpoint)
                if isinstance(node, ast.For) and hasattr(call_resolver, 'iteration_completed'):
                    call_resolver.iteration_completed(node)
                result.append(item)
            elif kind in ('Try', 'TryExcept', 'TryFinally'):
                before = set(strings)
                checkpoint = call_resolver.checkpoint() if hasattr(call_resolver, 'checkpoint') else None
                prefixes = [checkpoint] if checkpoint is not None else []
                exception_states.append(prefixes)
                tried = exception_body(node.body, 'body', guard)
                exception_states.pop()
                normal = exception_body(getattr(node, 'orelse', ()), 'else', guard)
                normal_state = call_resolver.checkpoint() if checkpoint is not None else None
                normal_strings = set(strings)
                handlers = []
                states = prefixes + [normal_state] if checkpoint is not None else []
                for handler in getattr(node, 'handlers', ()):
                    # An exception can arise at any prefix of the body. Alias
                    # merging retains both entry and body possibilities.
                    if checkpoint is not None:
                        call_resolver.restore(checkpoint)
                        for state in prefixes[1:]:
                            call_resolver.merge(state)
                        call_resolver.merge(normal_state)
                    strings.clear(); strings.update(before & normal_strings)
                    if handler.name and hasattr(call_resolver, 'deleted'):
                        target = ast.Name(id=handler.name, ctx=ast.Store()) if isinstance(handler.name, string_types) else handler.name
                        call_resolver.deleted(target)
                    type_effects = call_effects(handler.type, guard) if handler.type is not None else []
                    exception = source(handler.type) if handler.type is not None else ''
                    handler_prefixes = []
                    exception_states.append(handler_prefixes)
                    handler_body = exception_body(handler.body, 'except', guard, exception)
                    exception_states.pop()
                    handlers.append({'op': 'except', 'exception': exception,
                                     'name': source(handler.name) if isinstance(handler.name, ast.AST) else handler.name or '',
                                     'body': handler_body, 'call_effects': type_effects})
                    normal_strings &= strings
                    if checkpoint is not None:
                        states.extend(handler_prefixes)
                        states.append(call_resolver.checkpoint())
                if checkpoint is not None:
                    call_resolver.restore(states[0])
                    for state in states[1:]:
                        call_resolver.merge(state)
                strings.clear(); strings.update(before & normal_strings)
                final = exception_body(getattr(node, 'finalbody', ()), 'finally', guard)
                result.append({'op': 'try', 'body': tried, 'else': handlers,
                               'normal': normal, 'finally': final, 'precision': 'conservative',
                               'exception_reads': [symbol.to_dict() for symbol in
                                   statement_reads(source(node), local_names, local_owner)[0]]})
            elif isinstance(node, ast.Raise):
                value = getattr(node, 'exc', None) or getattr(node, 'type', None)
                added = call_effects(value, guard) if value is not None else []
                cause = getattr(node, 'cause', None)
                if cause is not None:
                    added.extend(call_effects(cause, guard))
                result.append({'op': 'raise', 'expression': expression(value).to_dict() if value is not None else None,
                               'call_effects': added})
                break
            elif isinstance(node, ast.Return):
                added = call_effects(node.value, guard) if node.value is not None else []
                if hasattr(call_resolver, 'returned'):
                    call_resolver.returned(node.value)
                result.append({"op": "return", "expression": expression(node.value).to_dict() if node.value is not None else None,
                               'call_effects': added})
                break
            elif isinstance(node, (ast.Break, ast.Continue, ast.Pass)):
                result.append({"op": kind.lower()})
                if not isinstance(node, ast.Pass):
                    break
            elif isinstance(node, ast.Global) or kind == "Nonlocal":
                result.append({"op": kind.lower(), "names": list(node.names)})
            elif isinstance(node, ast.FunctionDef):
                for decorator in node.decorator_list:
                    calls(decorator, guard)
                for default in list(node.args.defaults) + list(getattr(node.args, "kw_defaults", ())):
                    if default is not None:
                        calls(default, guard)
                if hasattr(call_resolver, 'function'):
                    call_resolver.function(node)
                result.append({"op": "define_function", "name": node.name, "source": source(node)})
            elif isinstance(node, (ast.Import, ast.ImportFrom)) and hasattr(call_resolver, 'imported') and call_resolver.imported(node):
                result.append({'op': 'pass'})
            else:
                effect = unknown(node, "unsupported-python:" + kind, guard)
                result.append({"op": "unknown", "source": source(node), "effect": effect.to_dict()})
        return result

    try:
        operations = statements(parse_python(source_text).body)
    except SyntaxError:
        effect = EffectIR("unknown", may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                          precision="unknown", reason="python-parse-error")
        effects.append(effect)
        operations = [{"op": "unknown", "source": text_value(source_text or ""), "effect": effect.to_dict()}]
    return {"version": 1, "operations": operations}, tuple(effects), tuple(controls)
