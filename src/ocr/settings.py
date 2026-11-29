"""OCR configuration defaults, migration and bounded public settings."""
from copy import deepcopy
import math
import re

DEFAULT_OCR = {
    'provider': 'local', 'display': 'position', 'interval_ms': 1000, 'timeout_seconds': 0,
    'openai': {'url': 'https://api.openai.com/v1', 'api_key': '', 'model': '',
               'instructions': '', 'max_tokens': 4096},
    'baidu': {'api_key': '', 'secret_key': ''},
    'tencent': {'secret_id': '', 'secret_key': '', 'region': 'ap-guangzhou'},
    'recognition': {'direction': 'auto', 'merge_lines': True, 'merge_distance': .65,
                    'confidence': .5, 'box_threshold': .5, 'unclip_ratio': 1.6},
    'image': {'scale': 1, 'rotation': 0, 'grayscale': False, 'contrast': 1,
              'denoise': False, 'invert': False, 'binary': 'none', 'threshold': 128},
    'text': {'rules': [], 'ignore': [], 'min_length': 1},
    'automation': {'mode': 'change', 'poll_ms': 200, 'stable_ms': 300,
                   'stable_tolerance': 0, 'duplicate_tolerance': 0, 'text_similarity': 100},
    'style': {'inherit': True, 'font_family': '', 'recent_fonts': [], 'color': '#ffffff', 'background': '#202020',
              'opacity': .8, 'window_opacity': 1, 'alignment': 'top_left', 'auto_fit': True,
              'min_size': 10, 'max_size': 0, 'show_source': False},
}


def normalize_ocr(saved):
    def merge(default, value):
        result = deepcopy(default)
        for key, item in value.items():
            result[key] = merge(default[key], item) if key in default and isinstance(default[key], dict) and isinstance(item, dict) else deepcopy(item)
        return result
    result = merge(DEFAULT_OCR, saved or {})
    result['display'] = 'position'  # Migrate the removed pane/both presentation modes.
    return result


def chrome_config(config):
    """OCR chrome may inherit pane styling; source-cover masks stay opaque."""
    style = normalize_ocr(config.get('ocr'))['style']
    if style['inherit']: return config
    return {**config, 'overlay_background_opacity':style['opacity'], 'overlay_opacity':style['window_opacity']}


def validate_ocr(value):
    def shape(data, defaults, path='ocr'):
        if not isinstance(data, dict) or set(data) != set(defaults):
            raise ValueError('Invalid settings: ' + path)
        for key, default in defaults.items():
            item = data[key]
            if isinstance(default, dict):
                shape(item, default, path+'.'+key)
            elif isinstance(default, (int, float)) and not isinstance(default, bool):
                if type(item) not in (int, float) or not math.isfinite(item):
                    raise ValueError('Invalid number: '+path+'.'+key)
            elif not isinstance(item, type(default)):
                raise ValueError('Invalid setting: '+path+'.'+key)
    shape(value, DEFAULT_OCR)
    for data, keys in ((value,('interval_ms','timeout_seconds')),
                       (value['openai'],('max_tokens',)),(value['text'],('min_length',)),
                       (value['image'],('rotation','threshold')),
                       (value['automation'],('poll_ms','stable_ms')),
                       (value['style'],('min_size','max_size'))):
        if any(type(data[key]) is not int for key in keys): raise ValueError('OCR setting requires an integer')
    def number(data, key, low, high):
        if not low <= data[key] <= high:
            raise ValueError('OCR value outside range: '+key)
    def choice(data, key, choices):
        if data[key] not in choices:
            raise ValueError('Unknown OCR option: '+key)
    choice(value, 'provider', ('local','openai','baidu','tencent'))
    choice(value, 'display', ('position',))
    number(value, 'interval_ms', 1000, 60000)
    number(value, 'timeout_seconds', 0, 3600)
    number(value['openai'], 'max_tokens', 128, 131072)
    r, image, text, auto, style = (value[k] for k in ('recognition','image','text','automation','style'))
    choice(r, 'direction', ('auto','horizontal','vertical'))
    for key in ('confidence','box_threshold'): number(r, key, 0, 1)
    number(r, 'merge_distance', 0, 5)
    number(r, 'unclip_ratio', 1, 5)
    choice(image, 'scale', (1,1.5,2,3))
    choice(image, 'rotation', (0,90,180,270))
    choice(image, 'binary', ('none','auto','manual'))
    number(image, 'contrast', .1, 5)
    number(image, 'threshold', 0, 255)
    number(text, 'min_length', 1, 10000)
    if any(not isinstance(s,str) for s in text['ignore']): raise ValueError('Invalid ignored text')
    for rule in text['rules']:
        if not isinstance(rule,dict) or set(rule) != {'enabled','source','replacement'} or type(rule['enabled']) is not bool or any(not isinstance(rule[k],str) for k in ('source','replacement')):
            raise ValueError('Invalid OCR replacement rule')
    choice(auto, 'mode', ('change','periodic'))
    number(auto, 'poll_ms', 50, 10000)
    number(auto, 'stable_ms', 0, 10000)
    for key in ('stable_tolerance','duplicate_tolerance','text_similarity'): number(auto, key, 0, 100)
    number(style, 'opacity', 0, 1)
    number(style, 'window_opacity', .1, 1)
    fonts = style['recent_fonts']
    if len(fonts) > 3 or any(not isinstance(font,str) or not font.strip() for font in fonts) or len(set(fonts)) != len(fonts):
        raise ValueError('Invalid recent OCR fonts')
    number(style, 'min_size', 6, 100)
    number(style, 'max_size', 0, 100)
    if style['max_size'] and style['min_size'] > style['max_size']: raise ValueError('OCR minimum font exceeds maximum')
    choice(style, 'alignment', ('top_left','top_center','top_right','center'))
    for key in ('color','background'):
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', style[key]): raise ValueError('Invalid OCR color')
    if value['openai']['url']:
        from urllib.parse import urlsplit
        parsed = urlsplit(value['openai']['url'])
        if parsed.scheme not in ('http','https') or not parsed.hostname: raise ValueError('Invalid OCR endpoint')
