"""Bounded screen side effects, including game callbacks and Screen Python."""
import ast

from .expressions import parse_expression_ir
from .expressions import source
from .model import EffectIR, SymbolRef
from .python_semantics import analyze_ir
from .screen_semantics import analyze_action_source
from .narrative_pruning import presentation_effect
from .static_values import substitute_source, constant_value
from .data_types import data_shape, merge_shapes, data_type, bind_shape, iterable_shape, proven_truth, finite_strings
from .function_registry import MUTATORS
from .runtime_compat import string_types
from .screen_semantics import screen_call_bindings, screen_use_invocation, screen_action_calls, screen_action_invocation, screen_scoped_bindings


def screen_global_names(registry, name, active=frozenset()):
    """Store dependencies of screen construction, excluding screen locals."""
    if name in active:
        return set()
    record = registry.screens.get(name, {})
    declared = set(record.get('parameters', ())) | {item['name'] for item in record.get('defaults', ())}
    result = set()
    for field in ('python', 'expressions', 'actions', 'uses', 'inputs', 'texts', 'defaults'):
        for item in record.get(field, ()):
            item = item if isinstance(item, dict) else {'source': item}
            local = declared | set(item.get('locals', {}))
            texts = [item.get('source', ''), item.get('guard', '')] + list(item.get('locals', {}).values())
            for loop in item.get('loops', ()):
                local.update(node.id for node in ast.walk(ast.parse(loop['variable'], mode='eval'))
                             if isinstance(node, ast.Name))
                texts.append(loop['expression'])
            for text in texts:
                if not text:
                    continue
                try:
                    tree = ast.parse(text)
                except SyntaxError:
                    continue
                bound = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
                result.update(node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
                              and isinstance(node.ctx, ast.Load) and node.id not in local | bound)
            if field == 'uses' and item.get('name'):
                result.update(screen_global_names(registry, item['name'], active | {name}))
    return result


def _reassigned_parameter_types(registry, record, bindings, argument_types, caller_scope, assigned):
    """Join scalar parameter types over every possible Screen Python write."""
    from .data_types import SCALARS
    parameters = set(record.get('parameters', ()))
    mutable = parameters & assigned
    if not mutable:
        return {}
    facts = dict(argument_types)
    for name, value in bindings.items():
        try:
            expression = ast.parse(value, mode='eval').body
        except SyntaxError:
            # summarize_screen reports invalid arguments in its normal pass.
            facts.pop(name, None)
            continue
        shape = data_shape(registry, expression,
                           caller_scope[0], local_types=argument_types)
        if shape:
            literal, known = constant_value(value)
            if known and isinstance(literal, string_types):
                shape = dict(shape, values=[literal])
            facts[name] = shape
    names = tuple(parameters | assigned | set(caller_scope[0]))
    for name in assigned - parameters:
        facts[name] = None
    candidates = {name: facts.get(name) for name in mutable}
    candidates = {name: {'type': shape} if isinstance(shape, string_types) else shape
                  for name, shape in candidates.items()}
    candidates = {name: shape if isinstance(shape, dict) and shape['type'] in SCALARS else None
                  for name, shape in candidates.items()}
    immutable_bindings = {name: value for name, value in bindings.items() if name not in assigned}
    writes = []
    for item in record.get('python', ()):
        body = ast.parse(item['source']).body
        targets = {node.id for statement in body for node in ast.walk(statement)
                   if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del))} & mutable
        if not targets:
            continue
        # Flattened screen guards do not retain internal Python or loop flow.
        # Keep those parameters unknown until that flow is represented.
        if item.get('loops') or any(not isinstance(statement, (ast.Assign, ast.Pass)) for statement in body):
            for name in targets:
                candidates[name] = None
            continue
        for statement in body:
            if not isinstance(statement, ast.Assign):
                continue
            for target in statement.targets:
                if isinstance(target, ast.Name) and target.id in mutable:
                    writes.append((target.id, statement.value, item.get('guard') or 'True'))
                elif not isinstance(target, ast.Name):
                    for name in targets:
                        candidates[name] = None
    for item in record.get('actions', ()):
        for call in ast.walk(ast.parse(item['source'] if isinstance(item, dict) else item, mode='eval')):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in (
                    'SetScreenVariable', 'SetLocalVariable', 'ToggleScreenVariable', 'ToggleLocalVariable'):
                name, known = constant_value(source(call.args[0])) if call.args else (None, False)
                for parameter in mutable:
                    if not known or parameter == name:
                        candidates[parameter] = None
    while True:
        previous = dict(candidates)
        facts.update(candidates)
        for name, value, guard in writes:
            if candidates[name] is None:
                continue
            condition = ast.parse(substitute_source(guard, immutable_bindings), mode='eval').body
            if proven_truth(registry, condition, names, local_types=facts) is False:
                continue
            expression = ast.parse(substitute_source(source(value), immutable_bindings), mode='eval').body
            shape = data_shape(registry, expression, names, local_types=facts)
            literal, known = constant_value(source(expression))
            if shape and known and isinstance(literal, string_types):
                shape = dict(shape, values=[literal])
            # Finite literal alternatives help prove a fallback unreachable.
            # Do not grow an unbounded value set for e.g. caption += suffix.
            if shape and any(isinstance(node, ast.Name) and node.id in mutable for node in ast.walk(expression)):
                shape = {'type': shape['type']}
            candidates[name] = merge_shapes([candidates[name], shape])
        if previous == candidates:
            return {name: {'type': shape['type']} for name, shape in candidates.items()
                    if shape and shape['type'] in SCALARS}


def screen_parameter_calls(registry, records, screens, parameter_labels):
    """Collect entry types only for labels that actually take arguments."""
    calls = []
    for screen in screens:
        pending = list(screen.actions)
        needs_types = False
        while pending:
            action = pending.pop()
            pending.extend(action.children)
            if action.kind not in ('call', 'jump', 'start', 'replay'):
                continue
            if action.target is None or action.kind != 'call':
                calls.append({'kind': action.kind, 'target': action.target, 'screen': screen.name,
                              'source': action.arguments[0].source if action.arguments else ''})
            elif action.target in parameter_labels:
                needs_types = True
        if needs_types:
            summarize_screen(registry, records[screen.name], label_calls=calls)
    return calls


def summarize_screen(registry, record, event='show', bindings=None, caller_scope=((), ''), argument_types=None, label_calls=None):
    if record is None:
        return (), ('unavailable-screen',)
    effects, unknown = [], []
    bindings = {name: value.strip() for name, value in (bindings or {}).items()}
    action_bindings = dict(bindings)
    argument_types = dict(argument_types or {})
    parameters = tuple(record.get('parameters', ()))
    assigned = {node.id for item in record.get('python', ()) for node in ast.walk(ast.parse(item['source']))
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
    mutable = set(parameters) & assigned
    parameter_types = _reassigned_parameter_types(registry, record, bindings, argument_types, caller_scope, assigned)
    mutable_arguments = mutable & set(bindings)
    if mutable & set(bindings):
        bindings = {key: value for key, value in bindings.items() if key not in mutable}
        action_bindings = {key: value for key, value in action_bindings.items() if key not in mutable}
    for name in mutable:
        argument_types.pop(name, None)
    argument_types.update(parameter_types)
    # A call argument is evaluated at its caller. Keeping its parameter here
    # avoids replaying the call when multiple child properties read the value.
    for name, value in list(bindings.items()):
        try:
            tree = ast.parse(value, mode='eval')
        except SyntaxError:
            unknown.append('invalid-screen-argument')
            effects.append(EffectIR('unknown', expression=parse_expression_ir(value),
                may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                precision='unknown', reason='invalid-screen-argument'))
            argument_types.pop(name, None)
            del bindings[name]
            continue
        kind = data_shape(registry, tree.body, caller_scope[0], local_types=argument_types)
        if kind:
            argument_types[name] = kind
        if any(isinstance(node, ast.Call) for node in ast.walk(tree)):
            del bindings[name]
            # Action-valued formals must still describe the callback when the
            # screen later invokes them. Only reuse expressions whose
            # construction has no game effects; caller evaluation stays once.
            evaluated = analyze_ir(value, caller_scope[0], caller_scope[1], registry.resolve_call)
            if any(effect.kind not in ('value', 'presentation_constructor') for effect in evaluated['effects']):
                action_bindings.pop(name, None)
    defaults = record.get('defaults', ())
    default_names = set(item['name'] for item in defaults if item['name'])
    mutable_defaults = set(assigned) & default_names
    mutated_contents = set()
    def base_name(node):
        while isinstance(node, (ast.Attribute, ast.Subscript)):
            node = node.value
        return node.id if isinstance(node, ast.Name) else ''
    for item in record.get('python', ()):
        for node in ast.walk(ast.parse(item['source'])):
            if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, ast.Store):
                mutated_contents.add(base_name(node))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in MUTATORS:
                mutated_contents.add(base_name(node.func.value))
    setters = []
    for item in record.get('actions', ()):
        text = item['source'] if isinstance(item, dict) else item
        for call in ast.walk(ast.parse(text, mode='eval')):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == 'Function':
                mutated_contents.update(base_name(node) for node in list(call.args[1:]) + [keyword.value for keyword in call.keywords])
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in (
                    'SetScreenVariable', 'SetLocalVariable', 'ToggleScreenVariable', 'ToggleLocalVariable'):
                value, known = constant_value(source(call.args[0])) if call.args else (None, False)
                if known:
                    if registry.native_action(call.func.id):
                        setters.append((value, call.args[1] if call.func.id.startswith('Set') and len(call.args) > 1 else ast.parse('True', mode='eval').body))
                    else:
                        mutable_defaults.update(default_names)
                else:
                    mutable_defaults.update(default_names)
    names = tuple(set(parameters) - set(bindings) | set(caller_scope[0]) | default_names)
    owner = caller_scope[1] or record['name']
    local_types = dict(argument_types)
    seen_defaults = set()
    for item in defaults:
        if item['name'] in mutable_defaults:
            continue
        # Keep translation calls until their native identity and table are
        # checked; syntax-only folding treats every spelling of _ as a marker.
        value = ast.parse(substitute_source(item['source'], bindings, fold=False), mode='eval').body
        shape = data_shape(registry, value, names, local_types=local_types)
        if shape and shape['type'] == 'string':
            texts = finite_strings(registry, value, names, local_types=local_types)
            if texts:
                shape = dict(shape, values=texts)
        if item['name'] in seen_defaults:
            shape = merge_shapes([local_types.get(item['name']), shape])
        seen_defaults.add(item['name'])
        if shape:
            local_types[item['name']] = shape
        else:
            local_types.pop(item['name'], None)
    # Native setters retain a type only when every assigned value agrees.
    # Revisit dependents after an unknown assignment removes a fact.
    changed = True
    while changed:
        changed = False
        for name, value in setters:
            if name not in local_types:
                continue
            shape = data_shape(registry, value, names, local_types=local_types)
            merged = merge_shapes([local_types[name], shape])
            if merged != local_types[name]:
                changed = True
                if merged:
                    local_types[name] = merged
                else:
                    del local_types[name]
    for name in mutated_contents:
        if isinstance(local_types.get(name), dict) and local_types[name]['type'] == 'container':
            local_types[name] = {'type': 'container'}
        elif isinstance(local_types.get(name), dict) and local_types[name]['type'].startswith('class:'):
            local_types[name] = {'type': local_types[name]['type']}
    def resolve(call, local_names=(), local_owner=''):
        return registry.resolve_call(call, local_names, local_owner, local_types=local_types)
    resolve.attribute = lambda node, local_names, local_owner: registry.attribute_effect(
        node, local_names, local_owner, local_types=local_types)
    resolve.setter = lambda node, value, local_names, local_owner: registry.property_effect(
        node, local_names, local_owner, local_types=local_types, value=value)
    resolve.assignment = lambda target, value: bind_shape(target, data_shape(registry, value, tuple(local_types), local_types=local_types), local_types)
    resolve.iteration = lambda target, value: bind_shape(target, iterable_shape(data_shape(registry, value, tuple(local_types), local_types=local_types)), local_types)
    resolve.checkpoint = lambda: dict(local_types)
    resolve.restore = lambda state: (local_types.clear(), local_types.update(state))
    def merge(state):
        for name in set(state) | set(local_types):
            left, right = state.get(name), local_types.get(name)
            local_types[name] = merge_shapes([fact if isinstance(fact, dict) or fact is None else {'type': fact} for fact in (left, right)])
    resolve.merge = merge
    def context(item):
        previous = dict(local_types)
        definitions = item.get('locals', {})
        item_bindings = screen_scoped_bindings(item, bindings)
        scoped = set(names) | set(parameters) | set(definitions)
        loops = item.get('loops', ())
        loop_names = {node.id for loop in loops for node in ast.walk(ast.parse(loop['variable'], mode='eval'))
                      if isinstance(node, ast.Name)}
        scoped.update(loop_names)
        # Screen records do not retain whether a local alias was assigned
        # before or inside a loop. Rebinding a screen formal cannot prove that
        # alias has the new loop value's type.
        shadowed_parameters = loop_names & set(parameters)
        ambiguous = {name for name, text in definitions.items() if any(
            isinstance(node, ast.Name) and node.id in shadowed_parameters
            for node in ast.walk(ast.parse(text, mode='eval')))}
        local_types.update((name, None) for name in definitions)
        def infer_definitions():
            for unused in range(len(definitions)):
                before = dict(local_types)
                for name, text in definitions.items():
                    local_types[name] = (None if name in ambiguous else data_shape(registry,
                        ast.parse(substitute_source(text, item_bindings, fold=False), mode='eval').body,
                        tuple(scoped), local_types=local_types))
                if before == local_types:
                    break
        infer_definitions()
        loop_bindings = dict(bindings)
        for loop in loops:
            target = ast.parse(loop['variable'], mode='eval').body
            value = ast.parse(substitute_source(loop['expression'], loop_bindings), mode='eval').body
            bind_shape(target, iterable_shape(data_shape(registry, value, tuple(scoped), local_types=local_types)), local_types)
            for node in ast.walk(target):
                if isinstance(node, ast.Name):
                    loop_bindings.pop(node.id, None)
            infer_definitions()
        return previous, tuple(scoped)
    # Action parsing uses the same registry contracts and callback behavior.
    resolve.__self__ = registry
    resolve.shape = lambda node, local_names=(): data_shape(registry, node, local_names, local_types=local_types)
    def at_guard(effect, guard, local_names):
        if guard == 'True':
            return effect
        return EffectIR(effect.kind, effect.target, effect.operator, effect.expression,
            effect.may_read, effect.may_write, effect.precision, effect.reason, effect.value_known,
            effect.value, parse_expression_ir('(%s) and (%s)' % (guard, effect.guard.source if effect.guard else 'True'),
                                              local_names, owner), effect.scopes)
    for used in record.get('uses', ()):
        used = {'name': used, 'arguments': []} if isinstance(used, string_types) else used
        name = used if isinstance(used, string_types) else used.get('name')
        if not name:
            unknown.append('dynamic-screen-use')
            continue
        child_bindings = {}
        child_types = {}
        use_guard = 'True'
        previous, use_names = context(used)
        use_names = set(use_names)
        child_types.update((name, shape) for name, shape in local_types.items() if name in use_names)
        if isinstance(used, dict):
            use_guard = substitute_source(used.get('guard') or 'True', screen_scoped_bindings(used, bindings))
            if proven_truth(registry, ast.parse(use_guard, mode='eval').body, tuple(use_names), local_types=local_types) is False:
                resolve.restore(previous)
                continue
            for loop in used.get('loops', ()):
                for node in ast.walk(ast.parse(loop['variable'], mode='eval')):
                    if isinstance(node, ast.Name):
                        use_names.add(node.id)
            invocation = screen_use_invocation(used, screen_scoped_bindings(used, bindings))
            arguments = invocation.parsed[1]['arguments'].arguments
            child_bindings, error = screen_call_bindings(invocation, registry.screens.get(name, {}))
            if error:
                unknown.append(error)
            for parameter, value in child_bindings.items():
                try:
                    tree = ast.parse(value.strip(), mode='eval')
                except SyntaxError:
                    continue  # The child retains the invalid argument boundary.
                kind = data_shape(registry, tree.body, tuple(use_names), local_types=local_types)
                if kind:
                    child_types[parameter] = kind
            # Use arguments are evaluated at this screen, independently of
            # whether their return values are needed by the nested screen.
            for keyword, value in arguments:
                effects.extend(at_guard(effect, use_guard, tuple(use_names)) for effect in analyze_ir(value, tuple(use_names), owner, resolve)['effects']
                               if not presentation_effect(effect) and effect.kind != 'value')
        added, errors = registry.screen_effects(name, event, child_bindings, (tuple(sorted(use_names)), owner), child_types)
        if use_guard != 'True':
            added = tuple(at_guard(effect, use_guard, tuple(use_names)) for effect in added)
        effects.extend(added); unknown.extend(errors)
        resolve.restore(previous)
    for index, item in enumerate(record.get('actions', ())):
        item = item if isinstance(item, dict) else {'source': item}
        item = dict(item, source=substitute_source(item['source'], screen_scoped_bindings(item, action_bindings)),
                    guard=substitute_source(item.get('guard') or 'True', screen_scoped_bindings(item, bindings)))
        guard_value, known = constant_value(item['guard'])
        if known and not guard_value:
            continue
        trigger = item.get('event')
        if event == 'hide' and trigger not in ('hide', 'replaced', 'dynamic'):
            continue
        if event != 'hide' and trigger in ('hide', 'replaced'):
            continue
        # A nonblocking show constructs buttons, but does not click them. Keep
        # argument/constructor evaluation; callbacks, jumps and nested screens
        # belong to the later interaction. Timers and on-show actions still run.
        deferred = event == 'display' and item.get('interaction') == 'button'
        previous, action_names = context(item)
        if proven_truth(registry, ast.parse(item['guard'], mode='eval').body, action_names, local_types=local_types) is False:
            resolve.restore(previous)
            continue
        parsed_action = None if deferred else analyze_action_source(item['source'], record['name'], (index,),
            parse_expression_ir(item['guard'], action_names, owner) if item.get('guard') else None,
            action_names, owner, call_resolver=resolve, sensitive=item.get('interaction', 'button') == 'button')
        action_guard = parsed_action.guard.source if parsed_action and parsed_action.guard else item['guard']
        available, closed = constant_value(action_guard)
        pending = [] if deferred or closed and not available else [parsed_action]
        while pending:
            action = pending.pop()
            if label_calls is not None and action.kind in ('call', 'jump', 'start', 'replay'):
                label_calls.append({'kind': action.kind, 'target': action.target,
                    'arguments': [(argument.keyword, argument.expression.source, argument.unpacking)
                                  for argument in action.call_arguments],
                    'types': dict(local_types), 'names': action_names, 'owner': owner})
            if action.kind == 'unknown' or 'unknown' in (action.precision.topology, action.precision.state):
                unknown.append(action.reason or 'unknown-screen-action')
            if action.kind in ('jump', 'call', 'start', 'return', 'end', 'rollback'):
                expression = parse_expression_ir(item['source'], action_names, owner)
                effects.append(EffectIR('screen_control', expression=expression, may_read=expression.reads,
                                        reason='screen-' + action.kind, guard=action.guard))
            # Return writes the caller's _return only on the selected outcome.
            # Those values live on the screen edges, never simultaneously on
            # the screen invocation (including for screens that are only shown).
            effects.extend(effect for effect in action.effects
                           if effect.kind != 'return_value' and not presentation_effect(effect))
            pending.extend(action.children)
        tree = ast.parse(item['source'], mode='eval')
        def construction(node):
            if isinstance(node, ast.Call):
                if not deferred and isinstance(node.func, ast.Name) and node.func.id == 'Function' and registry.native_action('Function'):
                    return  # Callback analysis already includes argument evaluation.
                if not isinstance(node.func, ast.Name) or not registry.native_action(node.func.id):
                    effects.extend(effect for effect in analyze_ir(source(node), action_names, owner, resolve)['effects']
                                   if not presentation_effect(effect) and effect.kind != 'value')
                    return
            for child in ast.iter_child_nodes(node):
                construction(child)
        construction(tree)
        if deferred:
            resolve.restore(previous)
            continue
        for call, guard in screen_action_calls(tree.body, registry, action_guard):
            invocation = screen_action_invocation(call, record['name'])
            if invocation is None:
                unknown.append('dynamic-screen-action')
                continue
            name = invocation.parsed[1]['name']
            hiding = call.func.id == 'Hide'
            if hiding:
                if invocation.parsed[1]['dynamic_keywords']:
                    unknown.append('dynamic-screen-action-arguments')
                immediate = invocation.parsed[1]['native_keywords'].get('immediately',
                    source(call.args[3]) if len(call.args) > 3 else 'False')
                value, known = constant_value(immediate)
                if known and value:
                    continue
                if not known:
                    guard = '(%s) and not (%s)' % (guard, immediate)
            if name == record['name'] and ((not hiding and call.func.id != 'ToggleScreen') or event == 'hide'):
                continue
            if hiding:
                child_bindings, error = {}, ''
            else:
                child_bindings, error = screen_call_bindings(invocation, registry.screens.get(name, {}))
            if error:
                unknown.append(error)
            child_types = {name: shape for name, shape in local_types.items() if name in action_names}
            for parameter, value in child_bindings.items():
                try:
                    kind = data_shape(registry, ast.parse(value.strip(), mode='eval').body, action_names, local_types=local_types)
                except SyntaxError:
                    continue
                if kind:
                    child_types[parameter] = kind
            show_guard = guard
            if call.func.id == 'ToggleScreen':
                layer = invocation.parsed[1]['native_keywords'].get('_layer', 'None')
                visible = 'renpy.get_screen(%r, layer=(%s))' % (name, layer)
                show_guard = '(%s) and not (%s)' % (guard, visible)
            if hiding:
                added, errors = registry.hide_screen_effects(name, child_bindings, (action_names, owner), child_types)
            else:
                added, errors = registry.screen_effects(name, 'display' if event == 'display' else 'show', child_bindings, (action_names, owner), child_types)
            effects.extend(at_guard(effect, show_guard, action_names) for effect in added); unknown.extend(errors)
            if call.func.id in ('ShowTransient', 'ToggleScreen'):
                hiding_bindings = {} if call.func.id == 'ToggleScreen' else child_bindings
                added, errors = (registry.hide_screen_effects(name, hiding_bindings, (action_names, owner)) if call.func.id == 'ToggleScreen'
                                 else registry.screen_effects(name, 'hide', hiding_bindings, (action_names, owner)))
                hide_guard = '(%s) and (%s)' % (guard, visible) if call.func.id == 'ToggleScreen' else guard
                effects.extend(at_guard(effect, hide_guard, action_names) for effect in added); unknown.extend(errors)
        resolve.restore(previous)
    for item in record.get('python', ()):
        if event == 'hide':
            continue
        guard = substitute_source(item.get('guard') or 'True', screen_scoped_bindings(item, bindings))
        value, known = constant_value(guard)
        if known and not value:
            continue
        tree = ast.parse(item['source'])
        global_names = {name for node in ast.walk(tree) if isinstance(node, ast.Global) for name in node.names}
        local = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)} - global_names
        previous, scoped = context(item)
        if proven_truth(registry, ast.parse(guard, mode='eval').body, scoped, local_types=local_types) is False:
            resolve.restore(previous)
            continue
        analyzed = analyze_ir(substitute_source(item['source'], screen_scoped_bindings(item, bindings), mode='exec'), tuple(set(scoped) | local), owner, resolve)
        effects.extend(at_guard(effect, guard, names) for effect in analyzed['effects'] if not presentation_effect(effect) and effect.kind != 'value' and
                       not (effect.kind == 'assign' and effect.target.kind == 'local'))
        resolve.restore(previous)
    for item in record.get('expressions', ()):
        if event == 'hide':
            continue
        guard = substitute_source(item.get('guard') or 'True', screen_scoped_bindings(item, bindings))
        value, known = constant_value(guard)
        if known and not value:
            continue
        previous, scoped = context(item)
        if proven_truth(registry, ast.parse(guard, mode='eval').body, scoped, local_types=local_types) is False:
            resolve.restore(previous)
            continue
        analyzed = analyze_ir(substitute_source(item['source'], screen_scoped_bindings(item, bindings), fold=False), scoped, owner, resolve)
        effects.extend(at_guard(effect, guard, names) for effect in analyzed['effects'] if not presentation_effect(effect) and effect.kind != 'value')
        resolve.restore(previous)
    if record.get('inspection_unknown'):
        unknown.append('unsupported-screen-syntax')
    # Screen-local values do not escape, except through an explicit Return.
    effects = [effect for effect in effects if not (effect.target and effect.target.kind == 'local'
               and effect.kind in ('assign', 'toggle'))]
    # Rebinding a screen local matters when it can reach story state or an
    # exit. A fully summarized presentation-only screen has no such consumer.
    # Keep child errors and input interactions, whose writes are modeled on
    # the screen outcomes rather than in this construction summary.
    if mutable_arguments and event != 'hide' and (effects or unknown or record.get('inputs')):
        unknown.append('mutable-screen-parameter')
    return tuple(effects), tuple(sorted(set(unknown)))
