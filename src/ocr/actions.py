"""Qt-free metadata for the screen OCR toolbar."""

TOOLBAR_ACTIONS = (
    ('refresh', 'ScanText', 'ocr.refresh'),
    ('pause', 'Pause', 'ocr.pause'),
    ('results', 'Languages', 'ocr.view_results'),
    ('passthrough', 'MousePointer2', 'overlay.passthrough'),
    ('toolbar_pinned', 'Pin', 'overlay.toolbar_pinned'),
    ('locked', 'Lock', 'overlay.locked'),
    ('settings', 'Settings2', 'ocr.adjustments'),
)
TOOLBAR_ACTION_IDS = frozenset(key for key, _, _ in TOOLBAR_ACTIONS)
