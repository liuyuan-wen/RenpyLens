# -*- coding: utf-8 -*-
"""Gallery evidence, kept separately from state that affects the story.

Read native Gallery registrations and plain data catalogs; never call game
unlock checks or inspect the player's existing persistent unlock state.
"""
import ast

from .engine_contracts import native_function
from .function_effects import plain_container
from .runtime_compat import static_attribute, string_types
from .expressions import source
from .gallery_static import CatalogReader, Unresolved
from .gallery_screens import screen_actions, without_ui
from .gallery_collections import filtered_images
from .gallery_mutations import method_events
from .model import stable_digest
from .function_source import function_syntax
from .static_values import constant_value
import types
from collections import OrderedDict
import re


def _mapping(value):
    return plain_container(value) and isinstance(value, dict)


def _sequence(value):
    return plain_container(value) and isinstance(value, (list, tuple))


def _native_fields(value):
    # Only native gallery objects reach here, not arbitrary game objects.
    return object.__getattribute__(value, '__dict__')


def _caption(reader, value):
    for name in ('title', 'name', 'sceneName'):
        try:
            text = value.get(name) if _mapping(value) else reader.field(value, name)
        except Unresolved:
            continue
        if isinstance(text, string_types):
            text = re.sub(r'\{[^}]*\}', '', text).strip()
            if text:
                return text
    return None


def _guard(reader, item, scope, ui_names):
    tree = ast.parse(item.get('guard') or 'True', mode='eval').body
    # Abstract page/tab defaults before folding them; otherwise only the
    # initially selected tab survives. Data parameters must be bound first.
    controls = {name for name in ui_names if name not in scope or isinstance(scope[name], (bool, int, float) + string_types) or scope[name] is None}
    return source(without_ui(reader.expand(without_ui(tree, controls), scope), ui_names))


def _text(reader, text, scope):
    value = reader.read(ast.parse(text, mode='eval').body, scope)
    if not isinstance(value, string_types):
        return None
    def substitute(match):
        expression = re.split(r'[!:]', match.group(1))[0]
        try:
            replacement = reader.read(ast.parse(expression, mode='eval').body, scope)
            if isinstance(replacement, string_types) or type(replacement) in (int, float):
                return replacement if isinstance(replacement, string_types) else str(replacement)
        except (SyntaxError, Unresolved):
            pass
        return match.group(0)
    return re.sub(r'\{[^}]*\}', '', re.sub(r'\[([^\[\]]+)\]', substitute, value)).strip()


def _condition(text):
    def boolean(node):
        if isinstance(node, ast.IfExp):
            return boolean(ast.BoolOp(op=ast.Or(), values=[ast.BoolOp(op=ast.And(), values=[node.test, node.body]),
                ast.BoolOp(op=ast.And(), values=[ast.UnaryOp(op=ast.Not(), operand=node.test), node.orelse])]))
        if isinstance(node, ast.BoolOp):
            values = OrderedDict()
            for child in node.values:
                child = boolean(child)
                value, known = constant_value(source(child))
                if known:
                    if isinstance(node.op, ast.And) and not value or isinstance(node.op, ast.Or) and value:
                        return ast.parse(repr(bool(value)), mode='eval').body
                    continue
                values[source(child)] = child
            if not values:
                return ast.parse(repr(isinstance(node.op, ast.And)), mode='eval').body
            return next(iter(values.values())) if len(values) == 1 else ast.BoolOp(op=node.op, values=list(values.values()))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            child = boolean(node.operand)
            if isinstance(child, ast.UnaryOp) and isinstance(child.op, ast.Not):
                return child.operand
            node = ast.UnaryOp(op=ast.Not(), operand=child)
        value, known = constant_value(source(node))
        return ast.parse(repr(bool(value)), mode='eval').body if known else node
    return source(boolean(ast.parse(text, mode='eval').body))


def _conditions(items, prior=()):
    result = []
    for item in items:
        fields = _native_fields(item)
        kind = type(item).__name__
        if kind.endswith('GalleryUnlockCondition'):
            result.extend('renpy.seen_image(%r)' % (' '.join(image) if isinstance(image, tuple) else image)
                          for image in fields.get('images', ()))
        elif kind.endswith('GalleryArbitraryCondition'):
            result.append(fields['condition'])
        elif kind.endswith('GalleryAllPriorCondition'):
            result.extend(prior)
    return result


def gallery_catalog(registry, screens=(), bindings=None):
    """Catalog native image galleries and data-driven replay scene entries.

    The latter supply display names for statically proven unlock writes. Their
    key alone never proves that an arbitrary persistent assignment is a gallery.
    """
    store = vars(registry.renpy.store)
    entries, aliases, seen = [], {}, set()
    reader = CatalogReader(registry)
    objects = {}
    if bindings is not None:
        bindings.update(reader=reader, objects=objects)
    getter_classes, replay_classes = {}, {}

    def data_entry(value, path):
        cls = type(value)
        if cls not in replay_classes:
            replay_classes[cls] = any('renpy.call_replay' in source(function_syntax(method, registry.renpy))
                                     for base in cls.__mro__ for method in vars(base).values() if type(method) is types.FunctionType
                                     and 'call_replay' in getattr(method, '__code__', getattr(method, 'func_code', None)).co_names)
        replay_class = replay_classes[cls]
        try:
            title = _caption(reader, value)
            if title is None and replay_class:
                title = reader.field(value, 'key')
        except Unresolved:
            return
        if not isinstance(title, string_types):
            return
        if replay_class:
            reader.references[id(value)] = path
            try:
                unlocked = reader.field(value, 'unlocked')
                if isinstance(unlocked, ast.AST):
                    condition = source(unlocked)
                    if 'persistent.' in condition:
                        entries.append(dict(id='catalog:' + stable_digest(path), title=title, condition=condition, kind='replay'))
                        objects[id(value)] = value
            except Unresolved:
                pass
        if cls not in getter_classes:
            methods = []
            for base in cls.__mro__:
                for name, method in vars(base).items():
                    if type(method) is not types.FunctionType:
                        continue
                    syntax = function_syntax(method, registry.renpy)
                    text = source(syntax) if syntax is not None else ''
                    if 'renpy.seen_label' in text or 'renpy.seen_image' in text:
                        methods.append(name)
            getter_classes[cls] = methods
        for name in getter_classes[cls]:
            call = ast.parse('item.%s()' % name, mode='eval').body
            returned = reader.returned(call, {'item': value})
            if returned is None:
                continue
            try:
                condition = reader.read(returned)
            except Unresolved:
                condition = source(returned)
            if not isinstance(condition, string_types) or not condition:
                continue
            kind = 'image' if 'seen_image' in condition else 'replay'
            entries.append(dict(id='catalog:' + stable_digest(path), title=title,
                                condition=condition, kind=kind))
            break
    def native_gallery(value, name):
        cls = type(value)
        if not native_function(
                static_attribute(cls, 'unlock', None), 'unlock', (), '00gallery.rpy'):
            return
        for button_name, button in _native_fields(value).get('buttons', {}).items():
            fields = _native_fields(button)
            base = _conditions(fields.get('conditions', ()))
            prior = []
            images = fields.get('images', ())
            conditions = []
            for image in images:
                data = _native_fields(image)
                tests = _conditions(data.get('conditions', ()), prior)
                prior.extend(tests)
                condition = ' and '.join('(%s)' % test for test in base + tests)
                conditions.append(condition or 'True')
            if conditions:
                # One native gallery button is one CG collection. Expression,
                # clothing and other image variants share its unlock identity;
                # retain every variant's requirements in the combined rule.
                entries.append(dict(id='%s:%s' % (name, button_name),
                    title=button_name if isinstance(button_name, string_types) else str(button_name),
                    condition=' or '.join('(%s)' % test for test in OrderedDict.fromkeys(conditions)),
                    kind='image', image_count=len(images)))

    def catalog(value, path):
        if id(value) in seen:
            return
        seen.add(id(value))
        if _mapping(value):
            unlock, replay = value.get('unlock'), value.get('replay')
            if _mapping(unlock) and _mapping(replay):
                key = unlock.get('condition')
                title = value.get('title') or value.get('name') or value.get('id')
                if isinstance(key, string_types) and isinstance(title, string_types):
                    aliases.setdefault(key, []).append(dict(title=title, key=key, kind='replay'))
            for key, child in value.items():
                catalog(child, path + '[%r]' % (key,))
        elif _sequence(value):
            for index, child in enumerate(value):
                catalog(child, path + '[%d]' % index)
        elif not plain_container(value):
            native_gallery(value, path)
            data_entry(value, path)

    for name, value in list(store.items()):
        if name != 'persistent':
            catalog(value, name)
    entries.extend(filtered_images(reader, screens))
    # Replay's default lock is a seen-label check; explicit locks often use
    # persistent flags. Read action syntax, without constructing Replay actions.
    if screens and registry.native_action('Replay'):
        for item, tree, scope, ui_names, screen in screen_actions(reader, screens):
            if item.get('loops') and re.search(r'gallery|album|(?:^|_)cg(?:_|$)', screen.get('name', ''), re.I):
                guard = _guard(reader, item, scope, ui_names)
                _, unconditional = constant_value(guard)
                if not unconditional:
                    for call in ast.walk(tree):
                        if not isinstance(call, ast.Call):
                            continue
                        name = source(call.func)
                        payloads = call.args[1:2] if name == 'SetVariable' else call.args[1:] + [kw.value for kw in call.keywords] if name in ('Show', 'ShowMenu') else []
                        for payload in payloads:
                            try:
                                image = reader.read(payload, scope)
                            except Unresolved:
                                continue
                            if isinstance(image, string_types) and re.search(r'\.(?:png|jpe?g|webp|avif|gif)$', image, re.I):
                                title = next((caption for caption in (_caption(reader, value) for value in scope.values()) if caption), image)
                                entries.append(dict(id='image:' + stable_digest([image, guard]), title=title, condition=guard, kind='image'))
            for call, replay_guard in reader.replay_calls(tree, scope):
                keywords = dict((item.arg, item.value) for item in call.keywords)
                target = call.args[0] if call.args else keywords.get('label')
                try:
                    label = reader.read(target, scope)
                except Unresolved:
                    continue
                if not isinstance(label, string_types):
                    continue
                namemap = getattr(getattr(getattr(registry.renpy, 'game', None), 'script', None), 'namemap', None)
                if namemap is not None and label not in namemap:
                    continue
                locked = keywords.get('locked', call.args[2] if len(call.args) > 2 else None)
                locked = reader.expand(locked, scope) if locked is not None else None
                if locked is None or source(locked) == 'None':
                    condition = 'renpy.seen_label(%r)' % label
                else:
                    value, known = constant_value(source(locked))
                    condition = 'not (%s)' % source(locked) if known or isinstance(locked, (ast.UnaryOp, ast.Compare, ast.BoolOp)) else (
                        '((%s) is None and renpy.seen_label(%r)) or ((%s) is not None and not (%s))' %
                        (source(locked), label, source(locked), source(locked)))
                guard = _guard(reader, item, scope, ui_names)
                if replay_guard != 'True':
                    guard = '(%s) and (%s)' % (guard, replay_guard)
                if guard == 'True':
                    guard = ''
                if condition == 'not (True)' or condition == 'not (False)' and not guard:
                    continue
                if guard:
                    condition = '(%s) and (%s)' % (guard, condition)
                title = label
                for value in scope.values():
                    caption = _caption(reader, value)
                    if caption:
                        title = caption
                # Indexed catalogs bind an integer, rather than the
                # entry itself, as the screen's loop variable.
                original_targets = [part for part in ast.walk(tree) if isinstance(part, ast.Attribute)]
                for part in original_targets:
                    try:
                        caption = _caption(reader, reader.read(part.value, scope))
                        if caption:
                            title = caption; break
                    except Unresolved:
                        pass
                texts = list(item.get('texts', ()))
                texts.extend(text for text in screen.get('texts', ()) if text.get('loops') == item.get('loops') and item.get('loops'))
                for text in texts:
                    try:
                        caption = _text(reader, text['source'], scope)
                        if isinstance(caption, string_types) and caption:
                            title = caption; break
                    except (Unresolved, SyntaxError):
                        pass
                entries.append(dict(id='replay:' + label + (':' + stable_digest(title) if title != label else ''), title=title, condition=condition, kind='replay'))
    # A data getter and a native button can describe the same named entry.
    combined = OrderedDict()
    for entry in entries:
        entry['condition'] = _condition(entry['condition'])
        if entry['condition'] in ('True', 'False'):
            continue
        previous = combined.get(entry['id'])
        if previous:
            entry['condition'] = _condition('(%s) or (%s)' % (previous['condition'], entry['condition']))
        combined[entry['id']] = entry
    entries = list(OrderedDict((stable_digest([entry['title'], entry['condition']]), entry) for entry in combined.values()).values())
    return dict(entries=entries, aliases=aliases, values=reader.values)


def annotate_gallery(ir, ast_nodes, registry, screens=()):
    """Keep evidence that story slicing would otherwise discard."""
    bindings = {}
    catalog = gallery_catalog(registry, screens, bindings)
    seen_images, seen_labels, dependencies = set(), set(), set()
    for entry in catalog['entries']:
        try:
            tree = ast.parse(entry['condition'], mode='eval')
        except SyntaxError:
            continue
        dependencies.update(part.id for part in ast.walk(tree) if isinstance(part, ast.Name))
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not call.args:
                continue
            if source(call.func) not in ('renpy.seen_image', 'renpy.seen_label'):
                continue
            try:
                value = ast.literal_eval(call.args[0])
            except (ValueError, TypeError):
                continue
            (seen_images if source(call.func).endswith('seen_image') else seen_labels).add(value)
    for identifier, node in ir.items():
        # A separate channel keeps gallery bookkeeping out of story conditions,
        # unknown boundaries, and the ordinary choice impact display.
        evidence = [effect.to_dict() for effect in node.effects if
            any(symbol.display().startswith('persistent.') or symbol.display().split('.')[0].split('[')[0] in dependencies
                for symbol in effect.may_write)
            or effect.target and (effect.target.display().startswith('persistent.')
                or effect.target.display().split('.')[0].split('[')[0] in dependencies)]
        if evidence:
            node.extra['gallery_effects'] = evidence
        native, events = ast_nodes.get(identifier), []
        if bindings['objects']:
            text = getattr(getattr(native, 'code', None), 'source', '')
            if not text:
                text = '\n'.join(effect.expression.source for effect in node.effects if effect.expression)
            events.extend(method_events(bindings['reader'], bindings['objects'], text))
        if node.kind == 'Label':
            label = getattr(native, 'name', None)
            if label in seen_labels:
                events.append('renpy.seen_label(%r)' % label)
        if node.kind in ('Scene', 'Show'):
            imspec = getattr(native, 'imspec', None)
            if imspec and imspec[0] and not imspec[1]:
                image = ' '.join(imspec[0])
                if image in seen_images:
                    events.append('renpy.seen_image(%r)' % image)
        if events:
            node.extra['gallery_events'] = events
    return catalog
