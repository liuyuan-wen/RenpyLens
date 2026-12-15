# -*- coding: utf-8 -*-
"""Ren'Py-owned text tokens and binding metadata; never evaluate a template."""
from __future__ import unicode_literals
import re
import hashlib
import json
import threading
from .runtime_compat import string_types, text_type, normalize_speaker_name


_ERROR_SCREENS = ('_exception', '_parse_errors')


def engine_error_screen(screen):
    name = getattr(screen, 'screen_name', ()) or ()
    name = name if isinstance(name, string_types) else name[0] if name else ''
    if name not in _ERROR_SCREENS:
        return False
    definition = getattr(screen, 'screen', None)
    function = getattr(definition, 'function', None)
    location = getattr(definition, 'location', None) or getattr(function, 'location', None)
    if not location:
        code = getattr(function, '__code__', getattr(function, 'func_code', None))
        location = (getattr(code, 'co_filename', ''),)
    path = str(location[0]).replace('\\', '/').lower()
    return path.endswith('renpy/common/_errorhandling.rpym')


def exception_active(renpy, scan_screens=True):
    guard = getattr(renpy, '_renpylens_exception_guard', None)
    if guard is not None and guard.get('active', 0):
        return True
    if not scan_screens:
        return False
    game = getattr(renpy, 'game', None)
    context = getattr(game, 'context', None)
    if context is None:
        return False
    scene = getattr(context(), 'scene_lists', None)
    return any(engine_error_screen(getattr(entry, 'displayable', None))
               for entries in (getattr(scene, 'layers', None) or {}).values()
               for entry in (entries or ()))


def install_exception_guard(renpy, on_enter=None):
    """Observe the engine's error interaction without replacing its handling."""
    module = getattr(getattr(renpy, 'display', None), 'error', None)
    original = getattr(module, 'call_exception_screen', None)
    guard = getattr(renpy, '_renpylens_exception_guard', None)
    if original is None:
        return lambda: None
    if guard is None or original is not guard['wrapper']:
        guard = dict(local=threading.local(), listeners=[], original=original, active=0)
        def call_exception_screen(screen_name, *args, **kwargs):
            if screen_name not in _ERROR_SCREENS:
                return original(screen_name, *args, **kwargs)
            local = guard['local']
            depth = getattr(local, 'depth', 0)
            local.depth = depth + 1
            guard['active'] += 1
            try:
                if not depth:
                    for callback in tuple(guard['listeners']):
                        callback()
                return original(screen_name, *args, **kwargs)
            finally:
                local.depth = depth
                guard['active'] -= 1
        guard['wrapper'] = module.call_exception_screen = call_exception_screen
        renpy._renpylens_exception_guard = guard
    listener = on_enter or (lambda: None)
    guard['listeners'].append(listener)
    def release():
        if listener in guard['listeners']:
            guard['listeners'].remove(listener)
        if not guard['listeners'] and module.call_exception_screen is guard['wrapper']:
            module.call_exception_screen = guard['original']
            if getattr(renpy, '_renpylens_exception_guard', None) is guard:
                del renpy._renpylens_exception_guard
    return release


def keycap(source, metadata):
    # Authored disambiguation marks a meaningful abbreviation (for example,
    # a save-page name). Preserve standalone shortcut keys and single
    # Latin field markers next to editable text in native input screens.
    marker = (metadata.get('purpose') == 'button_label'
              or metadata.get('context_key') == 'input/other_ui')
    return (marker and not metadata.get('disambiguation')
            and not metadata.get('official_translation') and len(source) == 1
            and ('A' <= source <= 'Z' or 'a' <= source <= 'z'))


def ui_binding(metadata):
    return dict((key,metadata.get(key,'')) for key in
                ('purpose','context_key','template','disambiguation'))


def page_visit(history):
    """An exact completed native prefix, unaffected by the current checkpoint."""
    if not history or not history.get('aligned'):
        return ''
    rows=[(row.get('checkpoint',''),row.get('what',''),normalize_speaker_name(row.get('who','')))
          for row in history.get('entries',())]
    prefix=[rows,history.get('choice_context','')]
    return hashlib.sha256(json.dumps(prefix,ensure_ascii=True,separators=(',',':')).encode('utf-8')).hexdigest()

def context_visit(history):
    """Portable binding: resolved dialogue context, independent of checkpoints."""
    if not history or not history.get('aligned'):
        return ''
    entries=history.get('entries',())[-8:]
    if len(entries)!=8 or any(row.get('entry_type','dialogue')!='dialogue' for row in entries):
        return ''
    rows=[]
    for row in entries:
        source=row.get('display_text') or row.get('what') or row.get('source','')
        for key,value in (row.get('token_values') or {}).items():
            source=source.replace(key,text_type(value))
        rows.append((source.strip(),normalize_speaker_name(row.get('who') or row.get('speaker',''))))
    return 'context-v1:'+hashlib.sha256(json.dumps([rows,history.get('choice_context','')],
        ensure_ascii=True,separators=(',',':')).encode('utf-8')).hexdigest()


def advance_choice_context(previous, menu_id, index):
    """Compact confirmed choices; the caller stores the digest in rollback state."""
    return hashlib.sha256(json.dumps([previous or '',menu_id,index],
        ensure_ascii=True,separators=(',',':')).encode('utf-8')).hexdigest()


def display_children(node):
    """Keep container declaration order; use visit for other displayables.

    ``children`` is not a Displayable API: custom displayables can use that
    name for counts or other metadata. Only sequences are container children.
    """
    children=getattr(node,'children',None)
    if isinstance(children,(list,tuple)):
        return children
    visit=getattr(node,'visit',None)
    return (visit() or ()) if callable(visit) else ()


def is_text_widget(renpy, widget):
    cls = getattr(getattr(getattr(renpy, 'text', None), 'text', None), 'Text', None)
    return isinstance(widget, cls) if cls is not None else type(widget).__name__ == 'Text'


def visible_token_count(tokens, tag_kind=2):
    """Exclude Ren'Py's layout-only future extend, marked by {done}.

    {_end} is a slow-text boundary within the current utterance; retain it
    and the remaining current text so ordinary {w}/{p} pauses keep their scope.
    """
    return next((index for index, pair in enumerate(tokens)
                 if pair[0] == tag_kind and pair[1] == 'done'), len(tokens))


def token_text(tokens, text_kind, paragraph_kind, tag_kind=2):
    return ''.join(value if kind == text_kind else '\n'
                   for kind, value in tokens[:visible_token_count(tokens, tag_kind)]
                   if kind == paragraph_kind or kind == text_kind and isinstance(value, string_types)).strip()


def template_metadata(widget, text_kind, paragraph_kind, tag_kind):
    parameter = getattr(widget, 'text_parameter', getattr(widget, 'text', ()))
    if isinstance(parameter, string_types):
        parameter = [parameter]
    if getattr(widget, 'tokenized', False):
        template = ''.join(value if kind == text_kind else '\n' if kind == paragraph_kind
                           else '{'+value+'}' if kind == tag_kind and isinstance(value, string_types) else ''
                           for kind, value in parameter)
    else:
        template = ''.join(part for part in parameter if isinstance(part, string_types))
    result = {'template':template}
    meanings = re.findall(r'(?<!\{)\{#([^{}]*)\}', template)
    if meanings:
        result['disambiguation'] = '\n'.join(meanings)
    return result


def contains_action(action, target):
    if action is target:
        return True
    if isinstance(action,(tuple,list)) or type(action).__name__ == 'RevertableList':
        return any(contains_action(child,target) for child in action)
    return False


def choice_index(action, location=None):
    if isinstance(action, (tuple, list)) or type(action).__name__ == 'RevertableList':
        for child in action:
            value = choice_index(child,location)
            if value is not None:
                return value
    elif type(action).__name__ in ('ChoiceReturn', 'Choice'):
        if location is not None and getattr(action,'location',location) != location:
            return None
        value = getattr(action, 'value', None)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def official_candidate(renpy, widget, source, template):
    """A native candidate only; the host alone confirms its target-language alias.

    Interpolation/custom-tag templates require their actual scope, which Text
    does not retain. Do not evaluate them again or guess an official result.
    """
    if getattr(widget,'tokenized',False) or not template or any(mark in template for mark in ('[','{')):
        return None
    preferences = getattr(getattr(renpy,'game',None),'preferences',None)
    language = getattr(preferences,'language',None)
    translate = getattr(getattr(renpy,'translation',None),'translate_string',None)
    if not isinstance(language,string_types) or not language or not callable(translate):
        return None
    # Preserve unconfirmed candidates on older hosts. New loaders publish
    # the exact canonical names and recognized language aliases at startup.
    languages = getattr(renpy, '_renpylens_official_languages', None)
    if languages is not None and language not in languages and language.lower() not in languages:
        return None
    translated = translate(template,language=language)
    if isinstance(translated,string_types) and translated != template and translated.strip() == source:
        return {'target_lang':language,'text':source}
    return None
