"""Target-language font resources and game typography."""
from copy import deepcopy

DEFAULT_FONT_ADAPTATION = {'enabled':False, 'overrides':{}}


def normalize_settings(value):
    value = value if isinstance(value, dict) else {}
    enabled = bool(value.get('enabled',False))
    overrides = deepcopy(value.get('overrides',{})) if isinstance(value.get('overrides'),dict) else {}
    # Scope keys reuse the existing persisted map of named font selections.
    overrides.setdefault('@overlay', {'display':{'family':'','style':''}} if enabled else {})
    return {'enabled':enabled, 'overrides':overrides}


def overlay_choice(config):
    settings = config.get('font_adaptation',{})
    scopes = settings.get('overrides',{})
    if '@overlay' not in scopes:
        return None if settings.get('enabled') else config.get('font_family','')
    selected = scopes['@overlay'].get('display')
    return (selected['family'] or None) if selected is not None else config.get('font_family','')


def game_layout_policy(config, game_id):
    """Read plugins.renpylens.fonts.layout (defaults and per-game overrides)."""
    from renpylens_semantics.typography import layout_policy
    settings = config.get('plugins',{}).get('renpylens.fonts',{}).get('layout',{})
    if not isinstance(settings,dict):
        settings = {}
    defaults = layout_policy(settings.get('defaults'))
    games = settings.get('games',{})
    local = games.get(game_id) if isinstance(games,dict) else None
    return layout_policy({**defaults,**local}) if isinstance(local,dict) else defaults


def embedded_config(config, game_id):
    from fonts.store import language
    settings = config.get('font_adaptation',{})
    scopes = settings.get('overrides',{})
    try:
        locale = language(config['target_lang'])['id']
    except ValueError:
        locale = ''
    local = scopes.get('@game/'+game_id+'/'+config['target_lang'],{}).get('default',{})
    enabled = settings.get('enabled',False) and bool(locale)
    choices = dict(scopes.get(locale,{})) if enabled else {}
    if local:
        choices = dict.fromkeys(('sans','serif','hand','heavy','pixel','fantasy'),local)
    base = choices.get('sans',{})
    if not enabled and not base.get('family'):
        family = overlay_choice(config)
        display = scopes.get('@overlay',{}).get('display') or {}
        base = {'family':family, 'style':display.get('style','') if family else ''}
    overrides = {locale:choices} if locale else {}
    return {**config,'font_family':base.get('family') or config['font_family'],'embedded_font_style':base.get('style',''),
            'layout_policy':game_layout_policy(config,game_id),
            'font_adaptation':{'enabled':enabled,'overrides':overrides}}
