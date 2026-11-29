# -*- coding: utf-8 -*-
"""Image catalogs whose screens filter plain data with an unlock predicate."""
import ast
import re

from .expressions import source
from .function_effects import plain_container
from .gallery_static import Unresolved
from .model import stable_digest
from .runtime_compat import string_types


def filtered_images(reader, screens):
    def collections(node, path=()):
        if isinstance(node, ast.Subscript):
            index = node.slice.value if isinstance(node.slice, getattr(ast, 'Index', ())) else node.slice
            for value, parent in collections(node.value, path):
                if isinstance(index, ast.Name) and plain_container(value) and isinstance(value, dict):
                    for key, child in value.items():
                        yield child, parent + (key,)
                else:
                    try:
                        yield value[reader.read(index)], parent
                    except (Unresolved, KeyError, IndexError, TypeError):
                        pass
        else:
            try:
                yield reader.read(node), path
            except Unresolved:
                pass

    for screen in screens:
        if not re.search(r'galler|album|(?:^|_)cg(?:_|$)', screen.get('name', ''), re.I):
            continue
        for item in screen.get('python', ()):
            try:
                tree = ast.parse(item['source'])
            except SyntaxError:
                continue
            for comp in ast.walk(tree):
                if not isinstance(comp, ast.ListComp) or len(comp.generators) != 1:
                    continue
                generator = comp.generators[0]
                if not generator.ifs:
                    continue
                for values, path in collections(generator.iter):
                    if not plain_container(values) or not isinstance(values, (list, tuple)):
                        continue
                    for index, value in enumerate(values):
                        scope = {}
                        reader.bind(generator.target, value, scope)
                        tests = [reader.expand(test, scope) for test in generator.ifs]
                        condition = ' and '.join('(%s)' % source(test) for test in tests)
                        if not any(proof in condition for proof in ('renpy.seen_image', 'persistent.')):
                            continue
                        try:
                            image = reader.read(comp.elt, scope)
                        except Unresolved:
                            continue
                        if not isinstance(image, string_types):
                            continue
                        title = u' / '.join(str(part) for part in path) if path else image
                        if len(values) > 1:
                            title += u' · %d' % (index + 1)
                        yield dict(id='image:' + stable_digest([path, image]), title=title, condition=condition, kind='image')
