# -*- coding: utf-8 -*-
"""Qt-free shortcut catalog, portable key names and context-aware conflicts."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ShortcutAction:
    id: str
    group: str
    scope: str
    default: str = ""
    allow_in_input: bool = False


SHORTCUT_DEFINITIONS = (
    ShortcutAction("toggle_overlay", "overlay", "native", "Ctrl+Q"),
    ShortcutAction("toggle_overlay_passthrough", "overlay", "native"),
    ShortcutAction("overlay_retranslate", "overlay", "native", "Ctrl+R"),
    ShortcutAction("ocr_capture", "ocr", "native", "Ctrl+O"),
    ShortcutAction("ocr_capture_current", "ocr", "native"),
    ShortcutAction("ocr_toggle_pause", "ocr", "native"),
    ShortcutAction("ocr_stop", "ocr", "native"),
    ShortcutAction("show_main", "application", "native", "Ctrl+Alt+M"),
    ShortcutAction("goto_application", "application", "application", "Ctrl+,", True),
    ShortcutAction("application_search", "application", "application", "Ctrl+F", True),
    ShortcutAction("application_save", "application", "application", "Ctrl+S", True),
    ShortcutAction("workbench_retranslate", "workbench", "workbench_texts", "Ctrl+Enter", True),
    ShortcutAction("workbench_previous", "workbench", "workbench_texts", "Alt+Up", True),
    ShortcutAction("workbench_next", "workbench", "workbench_texts", "Alt+Down", True),
    ShortcutAction("workbench_edit", "workbench", "workbench_texts", "F2", True),
)
SHORTCUT_ACTIONS = tuple(item.id for item in SHORTCUT_DEFINITIONS)
SHORTCUT_BY_ID = {item.id: item for item in SHORTCUT_DEFINITIONS}
DEFAULT_SHORTCUTS = {item.id: item.default for item in SHORTCUT_DEFINITIONS}
NATIVE_SHORTCUT_ACTIONS = tuple(item.id for item in SHORTCUT_DEFINITIONS if item.scope == "native")
LEGACY_SHORTCUT_ACTIONS = ("toggle_overlay", "toggle_overlay_passthrough")


def scopes_overlap(left, right):
    if 'native' in (left, right): return True
    return bool(_CONTEXTS.get(left, {left}) & _CONTEXTS.get(right, {right}))


def shortcut_catalog(extra=()):
    actions = [
        {**asdict(item)} for item in SHORTCUT_DEFINITIONS
    ] + list(extra)
    return [
        {
            **item,
            "conflicts_with": [
                other['id'] for other in actions
                if other['id'] != item['id'] and scopes_overlap(item['scope'], other['scope'])
            ],
        }
        for item in actions
    ]


def normalize_shortcut(value: object) -> str:
    """Normalize one chord, also accepting Qt's older multi-chord strings."""
    text = str(value or "").strip()
    if not text:
        return ""
    # A comma following '+' (or on its own) is the actual key, not a separator.
    comma = text.find(",")
    if comma >= 0:
        text = text[:comma + (1 if comma == 0 or text[comma - 1] == "+" else 0)].strip()
    pieces = text.split("+")
    key = pieces.pop().strip()
    if not key and pieces and pieces[-1] == "":
        pieces.pop()
        key = "+"
    aliases = {"control": "Ctrl", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift",
               "meta": "Meta", "cmd": "Meta", "command": "Meta", "win": "Meta"}
    modifiers = {aliases.get(item.strip().lower(), "") for item in pieces}
    if "" in modifiers or not key:
        return ""
    keys = {"escape": "Esc", "esc": "Esc", "delete": "Del", "del": "Del",
            "insert": "Ins", "ins": "Ins", "pageup": "PgUp", "pgup": "PgUp",
            "pagedown": "PgDown", "pgdown": "PgDown", "space": "Space", "backspace": "Backspace",
            "return": "Enter", "enter": "Enter", "tab": "Tab", "home": "Home", "end": "End",
            "left": "Left", "right": "Right", "up": "Up", "down": "Down",
            "arrowleft": "Left", "arrowright": "Right", "arrowup": "Up", "arrowdown": "Down"}
    key = keys.get(key.lower(), key.upper() if len(key) == 1 or key.lower().startswith("f") else key)
    shifted = dict(zip('~!@#$%^&*()_+{}|:"<>?', '`1234567890-=[]\\;\',./'))
    if key in shifted:
        key = shifted[key]
        modifiers.add('Shift')
    return "+".join([item for item in ("Meta", "Ctrl", "Alt", "Shift") if item in modifiers] + [key])


_CONTEXTS = {
    "application": {"home", "library", "workbench_texts", "workbench_characters", "other"},
}


def shortcut_scopes_overlap(first: str, second: str) -> bool:
    left, right = SHORTCUT_BY_ID[first].scope, SHORTCUT_BY_ID[second].scope
    return scopes_overlap(left, right)


def find_shortcut_conflicts(shortcuts: dict[str, str], extra=()) -> list[tuple[str, str]]:
    catalog = shortcut_catalog(extra)
    actions = {row['id']:row for row in catalog}
    seen: dict[str, list[str]] = {}
    conflicts = []
    for action in actions:
        chord = normalize_shortcut(shortcuts.get(action, "")).casefold()
        if not chord:
            continue
        for previous in seen.get(chord, []):
            if scopes_overlap(actions[previous]['scope'], actions[action]['scope']):
                conflicts.append((previous, action))
        seen.setdefault(chord, []).append(action)
    return conflicts


def resolve_shortcuts(config: dict | None) -> dict[str, str]:
    saved = (config or {}).get("shortcuts", {})
    saved = saved if isinstance(saved, dict) else {}
    result = {action: normalize_shortcut(saved[action]) for action in SHORTCUT_ACTIONS if action in saved}
    # Preserve explicit choices first; old defaults have priority over newly added ones.
    for action in dict.fromkeys((*LEGACY_SHORTCUT_ACTIONS, *SHORTCUT_ACTIONS)):
        if action in result:
            continue
        value = DEFAULT_SHORTCUTS[action]
        conflict = any(value and value.casefold() == chord.casefold() and shortcut_scopes_overlap(action, other)
                       for other, chord in result.items())
        result[action] = "" if conflict else value
    return {**{action: result[action] for action in SHORTCUT_ACTIONS},
            **{action:normalize_shortcut(value) for action,value in saved.items() if action.startswith('plugin:')}}
