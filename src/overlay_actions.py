"""Qt-free overlay action metadata shared by presentation and settings."""

TOOLBAR_ACTIONS = (
    ('drag', 'GripHorizontal', None),
    ('show_home', 'House', None),
    ('select_game_window', 'MousePointerClick', None),
    ('embedded', 'AppWindowText', None),
    ('hide_text', 'CaptionsOff', None),
    ('copy', 'Copy', None),
    ('edit_dialogue', 'SquarePen', None),
    ('translation_toggle', 'Pause', None),
    ('retranslate', 'RotateCw', None),
    ('ocr', 'ScanText', None),
    ('show_original', 'Languages', 'overlay_show_original'),
    ('show_workbench', 'PanelsTopLeft', None),
    ('toolbar_pinned', 'Pin', 'overlay_toolbar_pinned'),
    ('locked', 'Lock', 'overlay_locked'),
    ('passthrough', 'MousePointer2', None),
    ('hide', 'EyeOff', None),
    ('appearance', 'Settings2', None),
)
TOOLBAR_ACTION_IDS = frozenset(key for key, _, _ in TOOLBAR_ACTIONS)
