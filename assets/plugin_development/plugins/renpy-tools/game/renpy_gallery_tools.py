# -*- coding: utf-8 -*-
"""Reversible gallery-screen adapters. Analysis never executes game predicates."""
import ast
import copy
import re
import types

from renpylens_semantics.game_sdk import (
    source, gallery_catalog, screen_actions, CatalogReader, Unresolved,
    FunctionRegistry, screen_source_records, string_types, static_attribute,
    SimpleNamespace, native_function, constant_value,
)
from .renpy_collection_gates import CollectionGates, key as expression_key


_active_gallery = None


def gallery_enabled():
    return _active_gallery is not None and _active_gallery.enabled


def temporary_gate_source():
    return "__import__('renpylens_semantics.game_sdk', fromlist=['predicate']).predicate(%r)" % __name__


def screen_registry(renpy):
    module = renpy.display.screen
    return getattr(module, 'screens', None) or getattr(module, 'screens_by_name', {})


def screen_ast(screen):
    return getattr(screen, 'ast', None) or getattr(screen, 'sl_screen', None)


def gallery_environment(renpy):
    """Restrict catalog analysis to gallery screen dependencies, not story data."""
    store = vars(renpy.store)
    names, dependencies, texts = set(), {'Replay', 'Gallery', 'Show', 'ShowMenu', 'SetVariable'}, {}
    def calls_replay(value, active=None):
        active = set() if active is None else active
        if type(value) is not types.FunctionType or id(value) in active:
            return False
        code = getattr(value, '__code__', getattr(value, 'func_code', None))
        namespace = getattr(value, '__globals__', getattr(value, 'func_globals', {}))
        return 'Replay' in code.co_names or 'call_replay' in code.co_names or any(
            calls_replay(namespace.get(name), active | {id(value)}) for name in code.co_names)
    for key, registered in list(screen_registry(renpy).items()):
        name = key[0] if isinstance(key, tuple) else key
        root = screen_ast(registered)
        if root is None:
            continue
        source_texts, pending, seen = [], [root], set()
        while pending:
            node = pending.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            source_texts.extend(text for _, text in getattr(node, 'keyword', ()) if isinstance(text, string_types))
            source_texts.extend(test for test, _ in getattr(node, 'entries', ()) if isinstance(test, string_types))
            for field in ('expression',):
                text = getattr(node, field, None)
                if isinstance(text, string_types): source_texts.append(text)
            code = getattr(node, 'code', None)
            if isinstance(getattr(code, 'source', None), string_types): source_texts.append(code.source)
            target = getattr(node, 'target', None)
            if isinstance(target, tuple): source_texts.append(repr(target[0]))
            pending.extend(GalleryTools.children(node))
        joined = '\n'.join(source_texts)
        texts[name] = source_texts
        identifiers = set(re.findall(r'\b[A-Za-z_]\w*\b', joined))
        if (re.search(r'galler|album|replay|(?:^|_)cg(?:_|$)', name, re.I)
                or 'Replay' in identifiers or re.search(r'\.(?:Action|make_button)\s*\(', joined)
                or any(calls_replay(store.get(identifier)) for identifier in identifiers)):
            names.add(name)
    changed = True
    while changed:
        changed = False
        for name, sources in texts.items():
            for target in list(names):
                if name not in names and any(re.search(r'[\"\']' + re.escape(target) + r'[\"\']', text) for text in sources):
                    names.add(name)
                    changed = True
    for name in names:
        for text in texts.get(name, ()):
            dependencies.update(re.findall(r'\b[A-Za-z_]\w*\b', text))
    for name, value in list(store.items()):
        if native_function(static_attribute(type(value), 'unlock', None), 'unlock', (), '00gallery.rpy'):
            dependencies.add(name)
    pending = list(dependencies)
    while pending:
        value = store.get(pending.pop())
        if type(value) is types.FunctionType:
            code = getattr(value, '__code__', getattr(value, 'func_code', None))
            for name in code.co_names:
                if name not in dependencies:
                    dependencies.add(name)
                    pending.append(name)
    facade = SimpleNamespace(**vars(renpy))
    facade.store = SimpleNamespace(**dict((name, store[name]) for name in dependencies if name in store and name != 'persistent'))
    facade.python = SimpleNamespace(store_dicts={'store':vars(facade.store)})
    return facade, names


class UnlockExpressions(object):
    """Only proven unlock terms are replaced; unrelated UI predicates survive."""
    def __init__(self, reader, conditions):
        self.reader = reader
        self.references = set()
        for condition in conditions:
            for node in ast.walk(ast.parse(condition, mode='eval')):
                if isinstance(node, (ast.Attribute, ast.Subscript, ast.Name)):
                    self.references.add(source(node))
        self.references.difference_update(('renpy', 'persistent', 'True', 'False', 'None'))

    def proven(self, node, scopes):
        for scope in scopes or [{}]:
            try:
                expanded = self.reader.expand(node, scope, fold=False)
            except (Unresolved, ValueError, TypeError, SyntaxError):
                continue
            parts = list(ast.walk(expanded))
            # Unknown calls can perform writes. They are not evaluated or bypassed.
            calls = [part for part in parts if isinstance(part, ast.Call)]
            if any(source(call.func) not in ('renpy.seen_label', 'renpy.seen_image', 'bool', 'len')
                   and not (isinstance(call.func, ast.Attribute) and call.func.attr == 'get'
                            and source(call.func.value).startswith('persistent.')) for call in calls):
                continue
            names = {part.id for part in parts if isinstance(part, ast.Name)}
            allowed = {'renpy', 'persistent', 'True', 'False', 'None', 'bool', 'len'}
            allowed.update(text.split('.')[0].split('[')[0] for text in self.references)
            if names - allowed:
                continue
            if any(isinstance(part, ast.Call) and source(part.func) in ('renpy.seen_label', 'renpy.seen_image')
                   or isinstance(part, (ast.Attribute, ast.Subscript)) and (
                       source(part) in self.references)
                   or isinstance(part, ast.Name) and part.id in self.references for part in parts):
                return True
        return False

    def rewrite(self, text, scopes, desired=True):
        tree = ast.parse(text, mode='eval')
        changed = [0]
        proof = self
        class Rewrite(ast.NodeTransformer):
            def visit(self, node):
                if isinstance(node, ast.BoolOp):
                    return self.generic_visit(node)
                if proof.proven(node, scopes):
                    changed[0] += 1
                    gate = temporary_gate_source()
                    return ast.parse('(%s) or (%s)' % (gate, source(node)) if desired else
                                     '(not (%s)) and (%s)' % (gate, source(node)), mode='eval').body
                return node
        tree.body = Rewrite().visit(tree.body)
        return source(tree.body), changed[0]


class GalleryTools(object):
    def __init__(self, renpy):
        global _active_gallery
        _active_gallery = self
        self.renpy = renpy
        self.enabled = False
        self.discovered = False
        self.methods, self.screens = [], []
        self.entries = self.adapted = self.skipped = 0
        self.scopes = {}

    def snapshot(self):
        support = ('unknown' if not self.discovered else 'unsupported' if not self.adapted
                   else 'partial' if self.skipped else 'supported')
        return dict(enabled=self.enabled, support=support, entries=self.entries,
                    adapted=self.adapted, skipped=self.skipped)

    def discover(self):
        if self.discovered:
            return
        environment, names = gallery_environment(self.renpy)
        registry = FunctionRegistry(environment)
        records = screen_source_records(self.renpy, names)
        catalog = gallery_catalog(registry, records)
        self.entries = len(catalog['entries'])
        reader = CatalogReader(registry)
        proof = UnlockExpressions(reader, [item['condition'] for item in catalog['entries']])
        self.proof, self.reader = proof, reader
        self.replay_native = registry.native_action('Replay') and native_function(
            static_attribute(vars(self.renpy.store).get('Replay'), 'get_sensitive', None),
            'get_sensitive', (), '00action_other.rpy')
        self.collection_gates = CollectionGates(self.renpy, reader, self.replay_native)
        self.gallery_names = set()
        for name, value in list(vars(self.renpy.store).items()):
            if native_function(static_attribute(type(value), 'unlock', None), 'unlock', (), '00gallery.rpy'):
                self.gallery_names.add(name)
                self.adapted += len(getattr(value, 'buttons', {}))
        safe_screens = set()
        for item, tree, scope, ui_names, screen in screen_actions(reader, records):
            name = screen['name']
            self.collection_gates.observe(name, item, tree, scope)
            self.scopes.setdefault(name, []).append(scope)
            if self.action_safe(tree, [scope]):
                safe_screens.add(name)
            elif list(reader.replay_calls(tree, scope)):
                self.skipped += 1
        # Filtered image catalogs carry positive image evidence from the analyzer.
        from renpylens_semantics.game_sdk import filtered_images
        for record in records:
            if list(filtered_images(reader, [record])):
                safe_screens.add(record['name'])
        safe_screens.update(self.collection_gates.locals)
        safe_screens.update(self.collection_gates.viewers)
        self.filtered_screens = safe_screens
        for key, registered in list(screen_registry(self.renpy).items()):
            name = key[0] if isinstance(key, tuple) else key
            original = screen_ast(registered)
            if name not in safe_screens or original is None:
                continue
            replacement = original.copy(self.renpy.sl2.slast.NOT_CONST)
            count, skipped = self.rewrite_screen(replacement, name)
            self.skipped += skipped
            if count:
                # Give copies fresh identities so Ren'Py does not reuse analyzed
                # AST/constant caches from the original screen.
                replacement.name = original.name
                replacement.version = original.version + 1
                self.screens.append((registered, original, replacement))
                self.adapted += count
        if self.entries and not self.adapted:
            self.skipped = max(1, self.skipped)
        self.discovered = True

    def action_safe(self, tree, scopes, allow_unlocked_replay=True):
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            name = source(call.func)
            if name == 'Replay' and self.replay_native:
                locked = next((kw.value for kw in call.keywords if kw.arg == 'locked'),
                              call.args[2] if len(call.args) > 2 else None)
                if not allow_unlocked_replay and locked is not None and constant_value(source(locked)) == (False, True):
                    # A replay that is already explicitly unlocked may sit
                    # behind a separate content or feature availability gate.
                    continue
                return True
            if isinstance(call.func, ast.Attribute) and call.func.attr in ('Action', 'make_button'):
                for scope in scopes or [{}]:
                    try:
                        receiver = self.reader.read(call.func.value, scope)
                    except Unresolved:
                        continue
                    if native_function(static_attribute(type(receiver), 'unlock', None), 'unlock', (), '00gallery.rpy'):
                        return True
            if name in ('Show', 'ShowMenu', 'SetVariable'):
                for argument in list(call.args[1:]) + [keyword.value for keyword in call.keywords]:
                    for scope in scopes or [{}]:
                        try:
                            value = self.reader.read(argument, scope)
                        except Unresolved:
                            continue
                        if isinstance(value, string_types) and value.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.avif')):
                            return True
        return False

    def subtree_action(self, node, scopes, allow_unlocked_replay=True):
        for key, value in getattr(node, 'keyword', ()):
            if key == 'action' and self.action_safe(ast.parse(value, mode='eval'), scopes, allow_unlocked_replay):
                return True
        return any(self.subtree_action(child, scopes, allow_unlocked_replay) for child in self.children(node))

    @staticmethod
    def children(node):
        result = list(getattr(node, 'children', ()))
        block = getattr(node, 'block', None)
        if block is not None:
            result.extend(block if isinstance(block, (list, tuple)) else [block])
        result.extend(entry[1] for entry in getattr(node, 'entries', ()))
        return result

    def rewrite_screen(self, root, name):
        counts = [0, 0]
        scopes = self.scopes.get(name, [{}])
        contexts, anchors, captions = {}, {}, []
        binding_epoch = [0]
        local_gates = self.collection_gates.locals.get(name, {})
        viewer_gates = self.collection_gates.viewers.get(name, {})
        gate_source = temporary_gate_source()

        def normalized(text):
            return ast.dump(ast.parse(text, mode='eval').body) if text is not None else None

        def index_contexts(node, path):
            kind = type(node).__name__
            if kind == 'SLFor':
                path += (('for', node.variable, normalized(node.expression)),)
            if kind in ('SLPython', 'SLDefault', 'SLUse', 'SLTransclude'):
                # Do not match a name across screen code that might rebind it.
                binding_epoch[0] += 1
            contexts[id(node)] = (path, binding_epoch[0])
            entries = getattr(node, 'entries', ()) or ()
            branches = dict((id(block), index) for index, (_, block) in enumerate(entries))
            tests = tuple(normalized(test) for test, _ in entries)
            for child in self.children(node):
                child_path = path
                if id(child) in branches:
                    child_path += ((kind, tests, branches[id(child)]),)
                index_contexts(child, child_path)

        layout = self.renpy.display.layout
        text_type = self.renpy.text.text.Text
        decoration_types = (text_type, layout.Null, layout.MultiBox, layout.Window)

        def caption_branches(entries):
            # Only text and layout siblings qualify. A separate widget can use
            # the same condition for an action or for unrelated screen logic.
            pending = [block for _, block in entries]
            has_text = False
            while pending:
                node = pending.pop()
                kind = type(node).__name__
                if kind == 'SLDisplayable':
                    displayable = node.displayable
                    if displayable not in decoration_types:
                        return False
                    has_text = has_text or displayable is text_type
                elif kind not in ('SLBlock', 'SLPass'):
                    return False
                if any(key in ('action', 'alternate', 'hovered', 'unhovered') for key, _ in getattr(node, 'keyword', ())):
                    return False
                pending.extend(self.children(node))
            return has_text

        index_contexts(root, ())

        def expression(text, desired=True):
            rewritten, count = self.proof.rewrite(text, scopes, desired)
            counts[0] += count
            return rewritten
        def has_action(node):
            return self.subtree_action(node, scopes, allow_unlocked_replay=not local_gates)
        def walk(node):
            entries = getattr(node, 'entries', None)
            if entries:
                result = []
                # Match a simple if/else at the same loop and parent-branch
                # scope, even when the replay and its title use separate grids.
                simple = entries[0][0] is not None and (len(entries) == 1 or
                    (len(entries) == 2 and entries[1][0] is None))
                match = (contexts[id(node)], type(node).__name__, normalized(entries[0][0])) if simple else None
                for index, (test, block) in enumerate(entries):
                    if test is not None:
                        if viewer_gates:
                            tree = ast.parse(test, mode='eval')
                            gates = self.collection_gates
                            class ViewerTerms(ast.NodeTransformer):
                                def visit_Call(self, call):
                                    ids = viewer_gates.get(expression_key(call))
                                    if ids:
                                        counts[0] += 1
                                        return gates.override(call, ids, gate_source)
                                    return call
                            test = source(ViewerTerms().visit(tree).body)
                        positive = has_action(block)
                        negative = any(has_action(other) for _, other in entries[index+1:])
                        if positive != negative:
                            before = counts[0]
                            test = expression(test, positive)
                            if simple and counts[0] != before:
                                anchors.setdefault(match, set()).add(test)
                            if before == counts[0] and any(isinstance(item, ast.Call) for item in ast.walk(ast.parse(test, mode='eval'))):
                                counts[1] += 1
                    result.append((test, block))
                node.entries = result
                if simple and caption_branches(entries):
                    captions.append((node, match))
            keywords = list(getattr(node, 'keyword', ()))
            safe = has_action(node)
            if keywords:
                rewritten = []
                for key, text in keywords:
                    if key == 'sensitive' and safe:
                        before = counts[0]
                        text = expression(text)
                        value, known = constant_value(text)
                        if before == counts[0] and not (known and value):
                            counts[1] += 1
                    elif key == 'action' and safe:
                        tree = ast.parse(text, mode='eval')
                        for call in ast.walk(tree):
                            if isinstance(call, ast.Call) and source(call.func) == 'Replay' and self.replay_native:
                                self.adapted += 1
                        # Native Replay handles its own lock; no Action is executed here.
                    rewritten.append((key, text))
                node.keyword = rewritten
            if type(node).__name__ == 'SLPython':
                code = node.code
                tree = ast.parse(code.source)
                changed = [0]
                proof = self.proof
                if local_gates and len(tree.body) == 1:
                    stmt = tree.body[0]
                    if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and
                            isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Call)):
                        loops = tuple((part[1], part[2]) for part in contexts[id(node)][0] if part[0] == 'for')
                        ids = local_gates.get((stmt.targets[0].id, expression_key(stmt.value), loops))
                        if ids:
                            stmt.value = self.collection_gates.override(stmt.value, ids, gate_source)
                            changed[0] += 1
                class Filters(ast.NodeTransformer):
                    def visit_comprehension(self, comp):
                        tests = []
                        for test in comp.ifs:
                            text, count = proof.rewrite(source(test), scopes)
                            changed[0] += count
                            tests.append(ast.parse(text, mode='eval').body)
                        comp.ifs = tests
                        return comp
                tree = Filters().visit(tree)
                if changed[0]:
                    node.code = copy.copy(code)
                    node.code.source = source(tree)
                    location = getattr(node, 'location', ('<renpylens-gallery>', 1))
                    node.code.bytecode = self.renpy.python.py_compile(node.code.source, 'exec', filename=location[0], lineno=location[1])
                    counts[0] += changed[0]
            for child in self.children(node):
                walk(child)
        walk(root)
        for node, match in captions:
            candidates = anchors.get(match, ())
            if len(candidates) == 1:
                node.entries[0] = (next(iter(candidates)), node.entries[0][1])
                counts[0] += 1
        return counts

    def set_enabled(self, enabled):
        self.discover()
        if enabled == self.enabled:
            return self.snapshot()
        if enabled and not self.adapted:
            return self.snapshot()
        if enabled:
            # Prepare all screen copies before installing any override, so a
            # preparation error cannot leave a half-applied gallery change.
            for registered, original, replacement in self.screens:
                if not replacement.prepared:
                    self.prepare_screen(replacement)
            for value in list(vars(self.renpy.store).values()):
                if not isinstance(value, type):
                    continue
                for method, filename in (('check_unlock', '00gallery.rpy'), ('get_sensitive', '00action_other.rpy')):
                    original = static_attribute(value, method, None)
                    if not native_function(original, method, (), filename):
                        continue
                    if method == 'get_sensitive' and value is not vars(self.renpy.store).get('Replay'):
                        continue
                    tools = self
                    # A factory keeps each original separate, including when another
                    # mod retains our wrapper after restoration.
                    def wrap(original):
                        def check(instance, *args, **kwargs):
                            return True if tools.enabled else original(instance, *args, **kwargs)
                        return check
                    wrapper = wrap(original)
                    self.methods.append((value, method, original, wrapper))
                    setattr(value, method, wrapper)
            for registered, original, replacement in self.screens:
                if registered.function is original:
                    registered.function, registered.ast = replacement, replacement
        self.enabled = enabled
        if not enabled:
            for cls, name, original, wrapper in self.methods:
                if static_attribute(cls, name, None) is wrapper:
                    setattr(cls, name, original)
            self.methods = []
            for registered, original, replacement in self.screens:
                if registered.function is replacement:
                    registered.function, registered.ast = original, original
        self.renpy.exports.restart_interaction()
        return self.snapshot()

    def prepare_screen(self, replacement):
        # Analyze copies without placing them in Ren'Py's on-disk SL cache.
        replacement.const_ast = replacement
        replacement.not_const_ast = (replacement.copy(self.renpy.sl2.slast.NOT_CONST)
                                      if replacement.has_transclude() else replacement)
        targets = ((replacement,) if replacement.not_const_ast is replacement
                   else (replacement, replacement.not_const_ast))
        for target in targets:
            analysis = target.analysis = self.renpy.sl2.slast.Analysis(None)
            if target.parameters:
                analysis.parameters(target.parameters)
            target.analyze(analysis)
            while not analysis.at_fixed_point():
                target.analyze(analysis)
        replacement.prepare_screen()
