"""Target-language font resources and game typography."""
from copy import deepcopy

DEFAULT_FONT_ADAPTATION = {'enabled':False, 'overrides':{}}


def normalize_settings(value):
    value = value if isinstance(value, dict) else {}
    return {'enabled':bool(value.get('enabled',False)),
            'overrides':deepcopy(value.get('overrides',{})) if isinstance(value.get('overrides'),dict) else {}}
