"""Canonical event text shared by offline scanning and the live observer."""
import re
def text(value):
    return str(value or '')

NAME = re.compile(r'\\(?:N[1-5]?|NC|NR)<([^>]+)>', re.I)
DYNAMIC = re.compile(r'\\(V|N|P)\[(\d+)\]', re.I)
FORMAT = re.compile(r'\\(?:C|I|FS|PX|PY|OW|OC|SE|SP|SM|SA|AF|AC|AN|PF)\[[^\]]*\]', re.I)


def normalize(value, converted=False):
    value = text(value)
    literal = '\ue000'
    value = value.replace('\\', literal) if converted else value.replace('\\\\', literal)
    value = value.replace('\x1b', '\\').replace('\r\n', '\n').replace('\r', '\n')
    value = NAME.sub('', value)
    value = DYNAMIC.sub(lambda m: f'⟦RL_{m[1].upper()}_{int(m[2])}⟧', value)
    value = re.sub(r'\\G(?![A-Za-z])', '⟦RL_G⟧', value, flags=re.I)
    value = FORMAT.sub('', value)
    value = re.sub(r'\\[.\|!><^{}$]', '', value)
    value = value.replace(literal, '\\')
    return value.strip()


def speaker(value):
    match = NAME.search(text(value).replace('\x1b', '\\'))
    return normalize(match[1]) if match else ''


def segment(raw, display=None, who='', values=None):
    source = normalize(raw)
    values = values or {}
    shown = normalize(display, converted=True) if display is not None else source
    for token, value in values.items(): shown = shown.replace(token, str(value))
    who = normalize(who) or speaker(raw)
    for token, value in values.items(): who = who.replace(token, str(value))
    return dict(source=source, display_text=shown, who=who,
                character_id='rpgmaker_vx_ace:' + (speaker(raw) or who) if who else '', token_values=values)
