"""Localize engine-identified standard interface values without model requests."""
from functools import lru_cache
from babel import Locale
from babel.dates import get_day_names, get_era_names, get_month_names
from renpylens_sdk.standard_ui import official_target_language, startup_labels
from renpylens_semantics.file_time import render_file_time
from renpylens_semantics.render_pack import ui_name_key


DATE_LOCALES = dict(zip(
    ('简体中文','繁體中文','English','日本語','한국어','Français','Deutsch','Español','Português','Русский','Italiano',
     'ไทย','Tiếng Việt','Bahasa Indonesia','العربية','Türkçe','Polski','Українська','Čeština','Magyar','Nederlands','Svenska'),
    ('zh_CN','zh_TW','en_US','ja_JP','ko_KR','fr_FR','de_DE','es_ES','pt_PT','ru_RU','it_IT',
     'th_TH','vi_VN','id_ID','ar','tr_TR','pl_PL','uk_UA','cs_CZ','hu_HU','nl_NL','sv_SE')))
_DISCLAIMER = {'简体中文':'免责声明','繁體中文':'免責聲明','日本語':'免責事項','한국어':'면책 고지'}


def translated_speaker(value, source, character_id=''):
    """Ignore source labels and prompt identity annotations echoed by a model."""
    value = str(value or '').strip()
    echo = value.casefold()
    source = source.strip().casefold()
    annotated = f'{source} ({character_id.casefold()})' if character_id else source
    return '' if echo in (source, annotated) else value


def localized_notice_heading(source, target_lang, profile):
    if (profile.get('entity_type') == 'term' and source.strip().casefold() == 'disclaimer'
            and profile.get('display_name','').strip().casefold() == source.strip().casefold()):
        return _DISCLAIMER.get(official_target_language(target_lang), '')
    return ''


@lru_cache(maxsize=32)
def file_time_labels(target_lang):
    locale = DATE_LOCALES.get(official_target_language(target_lang))
    if not locale:
        return {}
    labels = {'format':Locale.parse(locale).date_formats['full'].format,
              'era':get_era_names(locale=locale)[1]}
    labels.update(('weekday:%d' % key, value) for key,value in get_day_names(locale=locale).items())
    labels.update(('month:%d' % key, value) for key,value in get_month_names(locale=locale).items())
    return labels


def localized_file_time(entry, target_lang):
    return render_file_time(entry['source'], entry, file_time_labels(target_lang))


def ui_name_labels(config, profiles):
    labels = {}
    if config.get('keep_original_names', True):
        return labels
    for profile in profiles:
        if profile.get('entity_type') != 'person' or not profile.get('character_id'):
            continue
        identity = profile['character_id']
        spellings = {profile['display_name']:profile.get('translated_name')}
        spellings.update((alias['source'], alias.get('translation')) for alias in profile.get('aliases', ()))
        spellings.update(profile.get('observed_name_translations', {}))
        for source, value in spellings.items():
            name = translated_speaker(value, source, identity)
            if name:
                for variable in profile.get('variable_ids', (identity,)):
                    labels[ui_name_key(variable, source)] = name
    return labels


def presentation_labels(config, profiles):
    language = config['target_lang']
    return {**startup_labels(language), 'file_time':file_time_labels(language),
            'ui_names':ui_name_labels(config, profiles)}
